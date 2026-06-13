from __future__ import annotations

import asyncio
import json
import logging
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, AsyncGenerator

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph

from app.common.types import (
    AgentResponse,
    AgentStatus,
    AgentStreamEvent,
    CaseContext,
)
from app.supervisor.dispatch_contract import (
    DispatchBackend,
)
from app.supervisor.prompts import PromptAssembler
from app.supervisor.utils.dispatch_builder import build_default_dispatch_backend
from app.supervisor.utils.stream_utils import (
    extract_agent_status,
    extract_message_from_json_response,
    extract_status_from_text,
    humanize_tool_name,
    humanize_tool_result,
)
from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs
from app.common.utils.providers import create_common_tool_provider
from app.common.utils.agent_tool_exposure import get_default_agent_tool_exposure
from app.supervisor.utils.providers import create_supervisor_tool_provider
from app.core.skill_loader import RuntimeSkillLoader
from app.core.tool_registry import build_tools
from app.core.context_store import CaseContextStore  # noqa: F401 -- re-export
from sap_cloud_sdk.core.telemetry import add_span_attribute

logger = logging.getLogger(__name__)

_LLM_TIMEOUT_SECONDS: int = 120
_DEFAULT_GRAPH_RECURSION_LIMIT: int = 50

_extract_message_from_json_response = extract_message_from_json_response
_humanize_tool_name = humanize_tool_name
_humanize_tool_result = humanize_tool_result
_extract_status_from_text = extract_status_from_text
_extract_agent_status = extract_agent_status


_build_default_dispatch_backend = build_default_dispatch_backend


_DISPATCH_TOOLS: frozenset[str] = frozenset({"dispatch_to_specialist"})


def _resolve_originating_agent_for_event(
    event: dict, dispatch_run_target: dict[str, str]
) -> str:
    """Classify a LangGraph astream_events tool event by its originating agent.

    The supervisor's ``astream_events`` callback chain transparently
    forwards tool events from sub-agent (proposal / changer) graphs
    when those sub-graphs are invoked inside dispatch tools. The
    LangGraph ``langgraph_node`` / ``checkpoint_ns`` metadata fields
    do NOT distinguish sub-agent calls (Stage 9 spike, 2026-05-22).

    The reliable signal is the callback ``parent_ids`` chain: every
    sub-agent tool event carries the dispatch tool's ``run_id`` in
    its ``parent_ids``. ``dispatch_run_target`` maps known dispatch
    run_ids to their target agent names (populated when a dispatch
    tool's own ``on_tool_start`` event fires earlier in the same
    request). Any event whose ``parent_ids`` contains a known
    dispatch run_id originates from that target agent. Otherwise,
    the event is supervisor-owned.
    """
    for parent_id in event.get("parent_ids", ()):
        target = dispatch_run_target.get(str(parent_id))
        if target:
            return target
    return "supervisor"


def _resolve_dispatch_target_for_event(
    *,
    tool_name: str,
    event: dict,
) -> str | None:
    """Resolve the target agent name for a dispatch-tool ``on_tool_start`` event.

    ``dispatch_to_specialist`` exposes ``target_agent_name`` directly on
    its tool input, so the answer is in ``event.data.input``.

    Returns ``None`` for non-dispatch tool names.
    """
    if tool_name == "dispatch_to_specialist":
        target = event.get("data", {}).get("input", {}).get("target_agent_name")
        return target if target else None
    return None


class SupervisorAgent:
    """Supervisor-first runtime that preserves the sample agent interface."""

    SUPPORTED_CONTENT_TYPES = ["text", "text/plain"]

    def __init__(
        self,
        *,
        llm: BaseChatModel | None = None,
        skill_loader: RuntimeSkillLoader | None = None,
        dispatch_backend: DispatchBackend | None = None,
        enforcer: object | None = None,
        memory_plugin: object | None = None,
        data_access_plugin: object | None = None,
    ) -> None:
        from app.guardrails.enforcer import Enforcer as _Enforcer

        self._enforcer: _Enforcer | None = None
        if isinstance(enforcer, _Enforcer):
            self._enforcer = enforcer
        if self._enforcer is None:
            try:
                self._enforcer = _Enforcer.from_yaml()
            except (FileNotFoundError, ValueError):
                logger.error("enforcer.init_failed", exc_info=True)
        self.skill_loader = skill_loader or self._build_skill_loader()

        resolved_memory = memory_plugin
        if resolved_memory is None:
            from app.plugins.resolver import resolve_memory_plugin

            resolved_memory = resolve_memory_plugin()

        from app.plugins.contracts import DataAccessPlugin

        resolved_data_access_plugin = data_access_plugin
        if resolved_data_access_plugin is not None:
            if isinstance(resolved_data_access_plugin, DataAccessPlugin):
                self._instrument_read_backend = (
                    resolved_data_access_plugin.create_instrument_read_backend()
                )
                changer_backend = resolved_data_access_plugin.create_changer_backend()
                self._mcp_langchain_tools: tuple[BaseTool, ...] = ()
                if hasattr(resolved_data_access_plugin, "mcp_langchain_tools"):
                    try:
                        self._mcp_langchain_tools = tuple(
                            resolved_data_access_plugin.mcp_langchain_tools()
                        )
                    except Exception:
                        logger.warning(
                            "agent.mcp_langchain_tools.fetch_failed",
                            exc_info=True,
                        )
            else:
                self._instrument_read_backend = None
                changer_backend = None
                self._mcp_langchain_tools = ()
        else:
            from app.plugins.resolver import resolve_data_access_plugin

            resolved_data_access_plugin = resolve_data_access_plugin()
            self._instrument_read_backend = (
                resolved_data_access_plugin.create_instrument_read_backend()
            )
            changer_backend = resolved_data_access_plugin.create_changer_backend()
            self._mcp_langchain_tools = ()
            if hasattr(resolved_data_access_plugin, "mcp_langchain_tools"):
                try:
                    self._mcp_langchain_tools = tuple(
                        resolved_data_access_plugin.mcp_langchain_tools()
                    )
                except Exception:
                    logger.warning(
                        "agent.mcp_langchain_tools.fetch_failed", exc_info=True
                    )
        if changer_backend is None:
            from app.plugins.resolver import resolve_data_access_plugin

            fallback_data_access = resolve_data_access_plugin()
            changer_backend = fallback_data_access.create_changer_backend()

        self.dispatch_backend = dispatch_backend or _build_default_dispatch_backend(
            enforcer=self._enforcer,
            data_access_plugin=(
                resolved_data_access_plugin
                if isinstance(resolved_data_access_plugin, DataAccessPlugin)
                else None
            ),
            memory_plugin=resolved_memory,
        )

        self._memory_plugin = resolved_memory
        self._case_context_store = self._memory_plugin.create_context_store()
        self._pending_action_store = self._memory_plugin.create_pending_action_store()
        from app.changer.hitl.executor import ApprovedActionExecutor

        self._approved_action_executor = ApprovedActionExecutor(
            changer_backend, self._pending_action_store
        )
        self.prompt_assembler = PromptAssembler(
            self.skill_loader, enforcer=self._enforcer
        )
        self.system_prompt = self.prompt_assembler.build_system_prompt()
        self._context_id: ContextVar[str] = ContextVar(
            "supervisor_context_id", default=""
        )
        self.tools = self._build_tools()
        from app.providers.llm.router import create_agent_llm

        self.llm = (llm or create_agent_llm("supervisor")).bind_tools(self.tools)
        # Per-request counters live in ContextVars so concurrent streams
        # on the same singleton agent do not race on shared instance
        # state. Each stream() entry calls .set(0); the value is read
        # from _call_model (LLM guard) and from on_tool_start. Because
        # ``asyncio.Task`` automatically copies the current context,
        # two concurrent stream() invocations on different tasks see
        # independent counters even though they share ``self``.
        self._llm_call_count_var: ContextVar[int] = ContextVar(
            "supervisor_llm_call_count", default=0
        )
        self._tool_call_count_var: ContextVar[int] = ContextVar(
            "supervisor_tool_call_count", default=0
        )
        self.graph = self._build_graph()
        self._checkpoint_eviction = self._memory_plugin.create_evictor(
            self._checkpointer
        )
        logger.info(
            "agent.ready",
            extra={
                "agent_name": "supervisor",
                "tool_count": len(self.tools),
                "tools": [t.name for t in self.tools],
            },
        )

    def _get_limits(self) -> object:
        from app.guardrails.types import EnforcementLimits

        if self._enforcer is not None and hasattr(self._enforcer, "config"):
            return self._enforcer.config.enforcement.limits
        return EnforcementLimits()

    def _build_skill_loader(self) -> RuntimeSkillLoader:
        app_dir = Path(__file__).resolve().parent.parent
        loader = RuntimeSkillLoader()
        disabled = (
            self._enforcer.disabled_skills_for("supervisor")
            if self._enforcer
            else set()
        )
        loader.load_skill_roots(
            [
                ("supervisor_local", app_dir / "supervisor" / "skills"),
                ("shared", app_dir / "common" / "skills"),
            ],
            disabled_skills=disabled,
        )
        return loader

    def _build_tools(self) -> list[BaseTool]:
        from app.supervisor.tools.context_tools import create_update_case_context_tool

        def _provide_context_id() -> str:
            return self._context_id.get("unknown-context")

        def _provide_case_context() -> CaseContext | None:
            return self._case_context

        disabled = (
            self._enforcer.disabled_tools_for("supervisor") if self._enforcer else set()
        )
        tools = build_tools(
            (
                create_common_tool_provider(
                    self.skill_loader,
                    enforcer=self._enforcer,
                    instrument_read_backend=self._instrument_read_backend,
                    mcp_langchain_tools=self._mcp_langchain_tools,
                    agent_tool_exposure=get_default_agent_tool_exposure(),
                ),
                create_supervisor_tool_provider(
                    self.dispatch_backend,
                    _provide_context_id,
                    case_context_provider=_provide_case_context,
                ),
            ),
            agent_name="supervisor",
            disabled_tools=disabled,
        )
        context_tool = create_update_case_context_tool(
            context_getter=_provide_case_context,
            context_setter=self._set_case_context,
            agent_name="supervisor",
        )
        if context_tool.name not in (disabled or set()):
            tools.append(context_tool)
        return tools

    @property
    def _case_context(self) -> CaseContext | None:
        ctx_id = self._context_id.get("")
        return self._case_context_store.get(ctx_id)

    def _set_case_context(self, ctx: CaseContext) -> None:
        ctx_id = self._context_id.get("")
        self._case_context_store.set(ctx_id, ctx)

    async def _try_handle_pending_action_followup(
        self,
        query: str,
        context_id: str,
    ) -> tuple[AgentStatus, str] | None:
        pending_action_store = getattr(self, "_pending_action_store", None)
        approved_action_executor = getattr(self, "_approved_action_executor", None)
        if pending_action_store is None or approved_action_executor is None:
            return None

        from app.changer.hitl.router import route_pending_action_message

        pending = pending_action_store.list_pending(context_id)
        if not pending:
            return None

        decision = route_pending_action_message(query, pending)
        if decision.kind == "approved" and decision.pending_action_id is not None:
            approved = pending_action_store.mark_status(
                decision.pending_action_id,
                "approved",
                expected_status="pending",
            )
            result = await approved_action_executor.execute(approved)
            return AgentStatus.completed, json.dumps(result)
        if decision.kind == "rejected" and decision.pending_action_id is not None:
            pending_action_store.mark_status(
                decision.pending_action_id,
                "rejected",
                expected_status="pending",
            )
            return AgentStatus.completed, "Canceled the pending treasury change."
        if decision.kind == "edit_requested":
            if decision.pending_action_id is not None:
                pending_action_store.mark_status(
                    decision.pending_action_id,
                    "superseded",
                    expected_status="pending",
                )
            return None
        if decision.kind == "question":
            return None
        return (
            AgentStatus.await_confirm,
            "Please confirm by explicitly mentioning the financial transaction number.",
        )

    def _cleanup_active_dispatches(self) -> None:
        pass

    def _build_graph(self) -> CompiledStateGraph:
        from langgraph.graph import START, MessagesState, StateGraph
        from langgraph.prebuilt import ToolNode, tools_condition

        from app.core.resilient_tool_node import ResilientToolNode

        self._checkpointer = self._memory_plugin.create_checkpointer()
        self._tool_node = ResilientToolNode.from_limits(
            ToolNode(self.tools), self._get_limits()
        )
        builder = StateGraph(MessagesState)
        builder.add_node("supervisor", self._call_model)
        builder.add_node("tools", self._tool_node)
        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges("supervisor", tools_condition)
        builder.add_edge("tools", "supervisor")
        return builder.compile(checkpointer=self._checkpointer)

    async def _call_model(self, state: dict[str, object]) -> dict[str, list]:
        from langchain_core.messages import AIMessage as _AIMessage, SystemMessage

        from app.core.message_trim import trim_for_llm
        from app.core.prompt_utils import build_cached_system_message

        limits = self._get_limits()
        max_llm = getattr(limits, "max_llm_calls_per_request", 0)
        new_count = self._llm_call_count_var.get() + 1
        self._llm_call_count_var.set(new_count)
        if max_llm > 0 and new_count > max_llm:
            logger.warning(
                "agent.llm_call_limit_exceeded",
                extra={
                    "context_id": self._context_id.get(""),
                    "agent_name": "supervisor",
                    "llm_call_count": new_count,
                    "max_llm_calls": max_llm,
                },
            )
            return {
                "messages": [
                    _AIMessage(
                        content=(
                            "I've done extensive analysis on your request but need "
                            "to wrap up here. Let me summarize what I've found so "
                            "far. If you need more detail, please ask a follow-up "
                            "question and I'll continue from where I left off."
                        )
                    )
                ]
            }

        messages = state["messages"]
        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [build_cached_system_message(self.system_prompt)] + messages
        messages = trim_for_llm(messages)
        logger.info(
            "agent.llm_call.start",
            extra={
                "context_id": self._context_id.get(""),
                "agent_name": "supervisor",
                "message_count": len(messages),
            },
        )
        try:
            from app.core.observability import track_llm_call
            from app.providers.llm.router import _extract_provider

            model_name = (
                getattr(self.llm, "model", None)
                or getattr(self.llm, "model_name", None)
                or "unknown"
            )
            async with track_llm_call(
                model=str(model_name),
                context_id=self._context_id.get(""),
                agent_name="supervisor",
                provider=_extract_provider(str(model_name)),
            ):
                response = await asyncio.wait_for(
                    self.llm.ainvoke(messages),
                    timeout=_LLM_TIMEOUT_SECONDS,
                )
        except asyncio.TimeoutError:
            logger.error(
                "agent.llm_timeout",
                extra={
                    "context_id": self._context_id.get(""),
                    "agent_name": "supervisor",
                    "timeout_seconds": _LLM_TIMEOUT_SECONDS,
                    "message_count": len(messages),
                },
            )
            raise
        triggered_tools = (
            [tc["name"] for tc in response.tool_calls] if response.tool_calls else None
        )
        try:
            from app.core.metering import get_step_counter

            step_counter = get_step_counter()
            if self._llm_call_count_var.get() == 1:
                step_counter.record_intent_classification(
                    description="supervisor first LLM call"
                )
                if triggered_tools:
                    step_counter.record_plan_generation(
                        description=f"plan: {triggered_tools}"
                    )
                else:
                    step_counter.record_format_response(
                        description="pure conversational reply"
                    )
            elif not triggered_tools:
                step_counter.record_format_response(
                    description="final formatting LLM call"
                )
        except Exception as e:
            logger.warning("[METERING] supervisor step record failed: %s", e)
        logger.info(
            "agent.llm_call.end",
            extra={
                "context_id": self._context_id.get(""),
                "agent_name": "supervisor",
                "message_count": len(messages),
                "triggered_tools": triggered_tools,
            },
        )
        return {"messages": [response]}

    _MAX_ACTIVE_DISPATCHES: int = 10_000

    async def stream(
        self, query: str, context_id: str
    ) -> AsyncGenerator[dict[str, object], None]:
        self._case_context_store.evict()
        self._cleanup_active_dispatches()
        eviction_task = asyncio.create_task(
            asyncio.to_thread(self._checkpoint_eviction.evict)
        )
        eviction_task.add_done_callback(
            lambda t: (
                logger.warning("eviction.task_failed", exc_info=t.exception())
                if not t.cancelled() and t.exception()
                else None
            )
        )
        self._tool_node.reset_budget()
        # Per-request counters: set without keeping the token because
        # ``agent_executor._log_run_summary`` reads
        # ``_tool_call_count_var`` AFTER this generator exits but
        # within the same ``request_lifecycle`` task, so we must NOT
        # reset the ContextVars in the finally block. The values
        # naturally clear when the task ends.
        self._llm_call_count_var.set(0)
        self._tool_call_count_var.set(0)
        from app.core.token_usage import reset_global_usage, reset_request_usage
        from app.core.metering import reset_step_counter

        reset_global_usage()
        usage_token = reset_request_usage()
        reset_step_counter()
        logger.info(
            "agent.invoked",
            extra={
                "context_id": context_id,
                "agent_name": "supervisor",
                "agent_input": query[:500] if query else "",
            },
        )
        yield AgentStreamEvent(
            status=AgentStatus.working,
            content="Analyzing your treasury request...",
        ).to_event_dict()
        context_token = self._context_id.set(context_id)
        tracker = None
        invocation_span = None
        try:
            from app.core.observability import track_agent_invocation_generator
            from app.providers.llm.router import _provider_for_llm

            provider = _provider_for_llm(getattr(self, "llm", None))
            tracker = track_agent_invocation_generator(
                agent_name="supervisor",
                context_id=context_id,
                provider=provider,
            )
            invocation_span = tracker.start()
            from langchain_core.messages import HumanMessage

            config = {
                "configurable": {"thread_id": context_id},
                "recursion_limit": getattr(
                    self._get_limits(),
                    "graph_recursion_limit",
                    _DEFAULT_GRAPH_RECURSION_LIMIT,
                ),
            }
            messages = [HumanMessage(content=query)]
            gated = await self._try_handle_pending_action_followup(query, context_id)
            if gated is not None:
                status = gated[0]
                response = gated[1]
                from app.supervisor.utils.envelope import compose_response_envelope

                envelope = compose_response_envelope(response, [])
                if invocation_span is not None:
                    invocation_span.set_attribute("agent.name", "supervisor")
                    invocation_span.set_attribute("response.length", str(len(response)))
                    invocation_span.set_attribute("agent.call_count", "0")
                    invocation_span.set_attribute("tool.call_count", "0")
                yield AgentStreamEvent(
                    status=status,
                    content=envelope.model_dump_json(),
                ).to_event_dict()
                tracker.finish()
                tracker = None
                return
            prior_state = await self.graph.aget_state(config)
            prior_count = len(prior_state.values.get("messages", []))

            emitted_tools: set[str] = set()
            dispatch_run_target: dict[str, str] = {}
            final_response: str | None = None

            async for event in self.graph.astream_events(
                {"messages": messages}, config, version="v2"
            ):
                kind = event.get("event", "")

                if kind == "on_tool_start":
                    tool_name = event.get("name", "unknown")
                    run_id = event.get("run_id", "")
                    if tool_name in _DISPATCH_TOOLS:
                        target = _resolve_dispatch_target_for_event(
                            tool_name=tool_name,
                            event=event,
                        )
                        if target:
                            dispatch_run_target[str(run_id)] = target
                    if run_id not in emitted_tools:
                        emitted_tools.add(run_id)
                        self._tool_call_count_var.set(
                            self._tool_call_count_var.get() + 1
                        )
                        originating = _resolve_originating_agent_for_event(
                            event, dispatch_run_target
                        )
                        logger.info(
                            "stream.tool_start",
                            extra={
                                "context_id": context_id,
                                "agent_name": originating,
                                "used_tool": tool_name,
                            },
                        )
                        yield AgentStreamEvent(
                            status=AgentStatus.working,
                            content=_humanize_tool_name(tool_name),
                        ).to_event_dict()

                elif kind == "on_tool_end":
                    tool_name = event.get("name", "unknown")
                    output = event.get("data", {}).get("output", "")
                    if not output:
                        output_str = ""
                    elif hasattr(output, "content"):
                        content = getattr(output, "content", "") or ""
                        if isinstance(content, list):
                            output_str = "\n".join(
                                item.get("text", "")
                                if isinstance(item, dict)
                                else str(item)
                                for item in content
                            )
                        else:
                            output_str = str(content)
                    else:
                        output_str = str(output)
                    summary = output_str[:200] if output_str else ""
                    originating = _resolve_originating_agent_for_event(
                        event, dispatch_run_target
                    )
                    logger.info(
                        "stream.tool_end",
                        extra={
                            "context_id": context_id,
                            "agent_name": originating,
                            "used_tool": tool_name,
                            "tool_output": summary[:500],
                        },
                    )
                    for attr_key, attr_val in extract_treasury_attrs(
                        tool_name, output_str
                    ).items():
                        add_span_attribute(attr_key, attr_val)

                elif kind == "on_chat_model_end":
                    msg = event.get("data", {}).get("output", None)
                    if msg and hasattr(msg, "content"):
                        content = msg.content
                        if isinstance(content, list):
                            content = "\n".join(str(item) for item in content)
                        final_response = str(content)

            result_state = await self.graph.aget_state(config)
            all_messages = result_state.values.get("messages", [])
            new_messages = all_messages[prior_count:]

            if final_response is None and all_messages:
                last_content = all_messages[-1].content
                if isinstance(last_content, list):
                    last_content = "\n".join(str(item) for item in last_content)
                final_response = str(last_content)

            response = final_response or "No response content."
            response = _extract_message_from_json_response(response)

            status = _extract_agent_status(new_messages)
            from app.core.token_usage import log_request_usage_summary

            log_request_usage_summary(agent_name="supervisor", context_id=context_id)
            logger.info(
                "agent.finished",
                extra={
                    "context_id": context_id,
                    "agent_name": "supervisor",
                    "status": status.value,
                    "agent_output": str(response)[:500],
                    "response_length": len(str(response)),
                    "llm_call_count": self._llm_call_count_var.get(),
                    "tool_call_count": self._tool_call_count_var.get(),
                },
            )
            from app.supervisor.utils.envelope import compose_response_envelope

            envelope = compose_response_envelope(str(response), new_messages)
            if invocation_span is not None:
                invocation_span.set_attribute("agent.name", "supervisor")
                invocation_span.set_attribute(
                    "response.length", str(len(str(response)))
                )
                invocation_span.set_attribute(
                    "agent.call_count", str(self._llm_call_count_var.get())
                )
                invocation_span.set_attribute(
                    "tool.call_count", str(self._tool_call_count_var.get())
                )
            yield AgentStreamEvent(
                status=status,
                content=envelope.model_dump_json(),
            ).to_event_dict()
            tracker.finish()
            tracker = None
        except RecursionError as exc:
            logger.warning(
                "agent.recursion_limit_reached",
                extra={
                    "context_id": context_id,
                    "agent_name": "supervisor",
                },
            )
            from app.supervisor.utils.envelope import (
                compose_response_envelope as _compose_fallback,
            )

            fallback_msg = (
                "I've been working through your request thoroughly but "
                "need to wrap up. Here is what I have so far. If you "
                "need more detail, please send a follow-up message."
            )
            recovered_text: str = fallback_msg
            recovered_envelope_json: str | None = None
            try:
                result_state = await self.graph.aget_state(config)
                all_msgs = result_state.values.get("messages", [])
                new_msgs = all_msgs[prior_count:]
                last_content = all_msgs[-1].content if all_msgs else ""
                if isinstance(last_content, list):
                    last_content = "\n".join(str(i) for i in last_content)
                recovered_text = (
                    _extract_message_from_json_response(str(last_content))
                    if last_content
                    else fallback_msg
                )
                envelope = _compose_fallback(recovered_text, new_msgs)
                recovered_envelope_json = envelope.model_dump_json()
            except Exception:
                recovered_envelope_json = None
            if invocation_span is not None:
                invocation_span.set_attribute("agent.name", "supervisor")
                invocation_span.set_attribute(
                    "response.length", str(len(recovered_text))
                )
                invocation_span.set_attribute(
                    "agent.call_count", str(self._llm_call_count_var.get())
                )
                invocation_span.set_attribute(
                    "tool.call_count", str(self._tool_call_count_var.get())
                )
            if tracker is not None:
                tracker.finish(error=exc)
                tracker = None
            if recovered_envelope_json is not None:
                yield AgentStreamEvent(
                    status=AgentStatus.completed,
                    content=recovered_envelope_json,
                ).to_event_dict()
            else:
                yield AgentStreamEvent(
                    status=AgentStatus.completed,
                    content=fallback_msg,
                ).to_event_dict()
        except Exception as exc:  # pragma: no cover - runtime safety
            if invocation_span is not None:
                invocation_span.set_attribute("agent.name", "supervisor")
                invocation_span.set_attribute("response.length", "0")
                invocation_span.set_attribute(
                    "agent.call_count", str(self._llm_call_count_var.get())
                )
                invocation_span.set_attribute(
                    "tool.call_count", str(self._tool_call_count_var.get())
                )
            if tracker is not None:
                tracker.finish(error=exc)
                tracker = None
            logger.error(
                "agent.error",
                extra={
                    "context_id": context_id,
                    "agent_name": "supervisor",
                    "error": str(exc)[:500],
                },
                exc_info=True,
            )
            yield AgentStreamEvent(
                status=AgentStatus.error,
                content="An internal error occurred. Please try again.",
            ).to_event_dict()
        finally:
            if tracker is not None:
                tracker.finish()
            from app.core.token_usage import get_global_usage_summary

            self._last_run_usage = get_global_usage_summary()
            try:
                await self._checkpointer.flush(context_id)
            except Exception:
                logger.warning("checkpointer.flush_failed", exc_info=True)
            try:
                self._context_id.reset(context_token)
            except ValueError:
                pass
            try:
                from app.core.token_usage import _request_usage

                _request_usage.reset(usage_token)
            except ValueError:
                pass

    _STATUS_TO_RESPONSE: dict[AgentStatus, str] = {
        AgentStatus.awaiting_input: "awaiting_input",
        AgentStatus.await_confirm: "await_confirm",
        AgentStatus.error: "error",
        AgentStatus.completed: "completed",
        AgentStatus.working: "completed",
    }

    def invoke(self, query: str, context_id: str) -> AgentResponse:
        try:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop is not None and loop.is_running():
                import concurrent.futures

                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    response_text, status = pool.submit(
                        asyncio.run, self._invoke_async(query, context_id)
                    ).result()
            else:
                response_text, status = asyncio.run(
                    self._invoke_async(query, context_id)
                )
            response_status = self._STATUS_TO_RESPONSE.get(status, "completed")
            return AgentResponse(status=response_status, message=response_text)
        except Exception:  # pragma: no cover - sync compatibility shim
            logger.error("agent.invoke.error", exc_info=True)
            return AgentResponse(
                status="error", message="An internal error occurred. Please try again."
            )

    async def _invoke_async(
        self, query: str, context_id: str
    ) -> tuple[str, AgentStatus]:
        context_token = self._context_id.set(context_id)
        from app.core.token_usage import (
            log_request_usage_summary,
            reset_global_usage,
            reset_request_usage,
        )
        from app.core.metering import reset_step_counter

        reset_global_usage()
        usage_token = reset_request_usage()
        reset_step_counter()
        self._llm_call_count_var.set(0)
        self._tool_call_count_var.set(0)
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

        from app.core.observability import (
            invoke_agent_span as _invoke_agent_span,
        )
        from app.providers.llm.router import _provider_for_llm

        provider = _provider_for_llm(getattr(self, "llm", None))

        try:
            with _invoke_agent_span(
                provider=provider,
                agent_name="supervisor",
                conversation_id=context_id,
                attributes={"context_id": context_id},
                propagate=True,
            ) as invocation_span:
                if invocation_span is not None:
                    invocation_span.set_attribute("agent.name", "supervisor")
                try:
                    config = {
                        "configurable": {"thread_id": context_id},
                        "recursion_limit": getattr(
                            self._get_limits(),
                            "graph_recursion_limit",
                            _DEFAULT_GRAPH_RECURSION_LIMIT,
                        ),
                    }
                    messages = [HumanMessage(content=query)]
                    gated = await self._try_handle_pending_action_followup(
                        query, context_id
                    )
                    if gated is not None:
                        status = gated[0]
                        response = gated[1]
                        from app.supervisor.utils.envelope import (
                            compose_response_envelope,
                        )

                        envelope = compose_response_envelope(response, [])
                        if invocation_span is not None:
                            invocation_span.set_attribute(
                                "response.length", str(len(response))
                            )
                            invocation_span.set_attribute("agent.call_count", "0")
                            invocation_span.set_attribute("tool.call_count", "0")
                        return envelope.model_dump_json(), status
                    result = await self.graph.ainvoke({"messages": messages}, config)
                    all_messages = result["messages"]
                    response = _extract_message_from_json_response(
                        str(all_messages[-1].content)
                    )
                    status = _extract_agent_status(all_messages)
                    llm_calls = sum(1 for m in all_messages if isinstance(m, AIMessage))
                    tool_calls = sum(
                        1 for m in all_messages if isinstance(m, ToolMessage)
                    )
                    if invocation_span is not None:
                        invocation_span.set_attribute(
                            "response.length", str(len(response))
                        )
                        invocation_span.set_attribute(
                            "agent.call_count", str(llm_calls)
                        )
                        invocation_span.set_attribute(
                            "tool.call_count", str(tool_calls)
                        )
                    log_request_usage_summary(
                        agent_name="supervisor", context_id=context_id
                    )
                    from app.supervisor.utils.envelope import compose_response_envelope

                    envelope = compose_response_envelope(response, all_messages)
                    return envelope.model_dump_json(), status
                except Exception:
                    if invocation_span is not None:
                        invocation_span.set_attribute("response.length", "0")
                        invocation_span.set_attribute(
                            "agent.call_count", str(self._llm_call_count_var.get())
                        )
                        invocation_span.set_attribute(
                            "tool.call_count", str(self._tool_call_count_var.get())
                        )
                    raise
        finally:
            try:
                self._context_id.reset(context_token)
            except ValueError:
                pass
            try:
                from app.core.token_usage import _request_usage

                _request_usage.reset(usage_token)
            except ValueError:
                pass
