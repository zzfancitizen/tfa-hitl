from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool
    from langgraph.graph.state import CompiledStateGraph

from app.changer.backend import ChangerBackend
from app.changer.prompts import ChangerPromptAssembler
from app.common.types import CaseContext
from app.common.utils.agent_tool_exposure import get_default_agent_tool_exposure
from app.core.prompt_utils import format_case_context_preamble
from app.core.skill_loader import RuntimeSkillLoader

logger = logging.getLogger(__name__)

_EXECUTION_TOOLS = frozenset({"change_amount_increase", "premature_payment"})


def _has_execution_evidence(messages: list[object]) -> bool:
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        if getattr(msg, "name", None) not in _EXECUTION_TOOLS:
            continue
        content = getattr(msg, "content", "")
        try:
            parsed = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(parsed, dict) and parsed.get("action") == "executed":
            return True
    return False


def _try_parse_as_changer_response(raw: str) -> str:
    from app.changer.types import ChangerResponse

    try:
        parsed = ChangerResponse.model_validate_json(raw)
        return parsed.model_dump_json()
    except (json.JSONDecodeError, ValueError):
        logger.warning(
            "agent.structured_parse_failed",
            extra={"raw": raw[:200]},
        )
        return json.dumps(
            {"status": "awaiting_input", "changeCase": "out_of_scope", "message": raw}
        )


class ChangerAgent:
    """Specialist agent for SAP TRM deal change execution (dealer)."""

    def __init__(
        self,
        *,
        llm: BaseChatModel | None = None,
        skill_loader: RuntimeSkillLoader | None = None,
        backend: ChangerBackend | None = None,
        enforcer: object | None = None,
        memory_plugin: object | None = None,
        memory_namespace: str = "",
    ) -> None:
        self._context_id: ContextVar[str] = ContextVar("changer_context_id", default="")
        self._memory_namespace = memory_namespace
        self._enforcer = enforcer
        if self._enforcer is None:
            try:
                from app.guardrails.enforcer import Enforcer

                self._enforcer = Enforcer.from_yaml()
            except (FileNotFoundError, ValueError):
                logger.warning(
                    "enforcer.init_failed — agent running WITHOUT guardrails",
                    exc_info=True,
                )
        self.skill_loader = skill_loader or self._build_skill_loader()
        if backend is not None:
            self.backend = backend
        else:
            from app.plugins.resolver import resolve_data_access_plugin

            self.backend = resolve_data_access_plugin().create_changer_backend()
        from app.plugins.resolver import resolve_data_access_plugin as _resolve_dap

        _dap = _resolve_dap()
        self._mcp_langchain_tools: tuple[BaseTool, ...] = ()
        if hasattr(_dap, "mcp_langchain_tools"):
            try:
                self._mcp_langchain_tools = tuple(_dap.mcp_langchain_tools())
            except Exception:
                logger.warning("agent.mcp_langchain_tools.fetch_failed", exc_info=True)
        if memory_plugin is None:
            from app.plugins.resolver import resolve_memory_plugin

            memory_plugin = resolve_memory_plugin()
        self._memory_plugin = memory_plugin
        self._pending_action_store = self._memory_plugin.create_pending_action_store()
        self.prompt_assembler = ChangerPromptAssembler(
            self.skill_loader, enforcer=self._enforcer
        )
        self.tools = self._build_tools()
        self.system_prompt = self.prompt_assembler.build_system_prompt(tools=self.tools)
        from app.providers.llm.router import create_agent_llm

        self.llm = llm or create_agent_llm("changer")
        self.graph = self._build_graph()
        self._checkpoint_eviction = self._memory_plugin.create_evictor(
            self._checkpointer
        )
        logger.info(
            "agent.ready",
            extra={
                "agent_name": "changer",
                "tool_count": len(self.tools),
                "tools": [t.name for t in self.tools],
            },
        )

    def _get_recursion_limit(self) -> int:
        if self._enforcer is not None and hasattr(self._enforcer, "config"):
            return self._enforcer.config.enforcement.limits.graph_recursion_limit
        return 50

    def _build_skill_loader(self) -> RuntimeSkillLoader:
        app_dir = Path(__file__).resolve().parent
        loader = RuntimeSkillLoader()
        from app.guardrails.enforcer import Enforcer

        disabled = (
            self._enforcer.disabled_skills_for("changer")
            if isinstance(self._enforcer, Enforcer)
            else set()
        )
        loader.load_skill_roots(
            [
                ("changer_local", app_dir / "skills"),
                ("shared", app_dir.parent / "common" / "skills"),
            ],
            disabled_skills=disabled,
        )
        return loader

    def _build_tools(self) -> list[BaseTool]:
        from app.changer.utils.providers import create_changer_tool_provider
        from app.common.utils.providers import create_common_tool_provider
        from app.core.tool_registry import build_tools

        from app.guardrails.enforcer import Enforcer

        disabled = (
            self._enforcer.disabled_tools_for("changer")
            if isinstance(self._enforcer, Enforcer)
            else set()
        )
        return build_tools(
            (
                create_common_tool_provider(
                    self.skill_loader,
                    enforcer=self._enforcer,
                    instrument_read_backend=self.backend,
                    mcp_langchain_tools=self._mcp_langchain_tools,
                    agent_tool_exposure=get_default_agent_tool_exposure(),
                ),
                create_changer_tool_provider(
                    self.backend,
                    enforcer=self._enforcer,
                    pending_action_store=self._pending_action_store,
                    context_id_provider=lambda: self._context_id.get(""),
                ),
            ),
            agent_name="changer",
            disabled_tools=disabled,
        )

    def _build_graph(self) -> CompiledStateGraph:
        from langchain.agents import create_agent
        from langchain.agents.structured_output import ToolStrategy

        from app.changer.types import ChangerResponse
        from app.core.message_trim import MessageTrimMiddleware
        from app.core.prompt_utils import build_cached_system_message

        self._checkpointer = self._memory_plugin.create_checkpointer(
            namespace=self._memory_namespace
        )
        return create_agent(
            model=self.llm,
            tools=self.tools,
            system_prompt=build_cached_system_message(self.system_prompt),
            response_format=ToolStrategy(ChangerResponse),
            middleware=[MessageTrimMiddleware()],
            checkpointer=self._checkpointer,
        )

    async def run(
        self,
        request: str,
        context_id: str,
        case_context: CaseContext | None = None,
    ) -> str:
        # Step accounting: this sub-agent does NOT call record_intent_classification
        # / record_format_response. The supervisor's dispatch tool call is already
        # recorded once in the parent StepCounter; adding sub-agent intent/format
        # rows here would double-count from the user's perspective. Tool work
        # inside this run() flows through ResilientToolNode.record_tool_call.
        import asyncio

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
        logger.info(
            "agent.invoked",
            extra={
                "context_id": context_id,
                "agent_name": "changer",
                "agent_input": request[:500] if request else "",
            },
        )
        from app.core.token_usage import snapshot_usage

        entry_snapshot = snapshot_usage()
        context_token = self._context_id.set(context_id)
        try:
            from app.core.observability import invoke_agent_span as _invoke_agent_span
            from app.providers.llm.router import _provider_for_llm

            provider = _provider_for_llm(getattr(self, "llm", None))

            with _invoke_agent_span(
                provider=provider,
                agent_name="changer",
                conversation_id=context_id,
                attributes={"context_id": context_id},
                propagate=True,
            ) as invocation_span:
                if invocation_span is not None:
                    invocation_span.set_attribute("agent.name", "changer")
                _changer_attrs_set = False
                try:
                    from langchain_core.messages import HumanMessage

                    preamble = (
                        format_case_context_preamble(case_context)
                        if case_context is not None
                        else ""
                    )
                    content = f"{preamble}\n\n{request}" if preamble else request
                    config = {
                        "configurable": {"thread_id": context_id},
                        "recursion_limit": self._get_recursion_limit(),
                    }
                    messages = [HumanMessage(content=content)]
                    result = await self.graph.ainvoke({"messages": messages}, config)

                    all_messages = result.get("messages", [])
                    tools_invoked = [
                        msg.name
                        for msg in all_messages
                        if isinstance(msg, ToolMessage) and hasattr(msg, "name")
                    ]
                    from langchain_core.messages import AIMessage

                    llm_call_count = sum(
                        1 for msg in all_messages if isinstance(msg, AIMessage)
                    )
                    logger.info(
                        "agent.tools_used",
                        extra={
                            "context_id": context_id,
                            "agent_name": "changer",
                            "tools_invoked": tools_invoked,
                        },
                    )

                    structured = result.get("structured_response")
                    if structured is not None:
                        ui_intent = getattr(structured, "ui_intent", "message_only")
                        has_evidence = _has_execution_evidence(all_messages)
                        logger.info(
                            "changer.structured_response",
                            extra={
                                "context_id": context_id,
                                "has_structured": True,
                                "status": getattr(structured, "status", ""),
                                "changeCase": getattr(structured, "changeCase", ""),
                                "ui_intent": ui_intent,
                                "has_execution_evidence": has_evidence,
                            },
                        )
                        if ui_intent == "show_change_result" and not has_evidence:
                            logger.warning(
                                "changer.ui_intent.no_execution_evidence",
                                extra={
                                    "context_id": context_id,
                                    "ui_intent": ui_intent,
                                    "status": getattr(structured, "status", ""),
                                },
                            )
                        response = structured.model_dump_json()
                        status = getattr(structured, "status", "error")
                    else:
                        raw = result["messages"][-1].content
                        if isinstance(raw, list):
                            raw = "\n".join(str(item) for item in raw)
                        logger.warning(
                            "changer.structured_response",
                            extra={
                                "context_id": context_id,
                                "has_structured": False,
                                "path": "soft_fallback",
                                "raw_preview": str(raw)[:300],
                            },
                        )
                        response = _try_parse_as_changer_response(str(raw))
                        status = json.loads(response).get("status", "error")
                    from app.core.token_usage import (
                        compute_usage_delta,
                        get_request_usage_summary,
                        log_request_usage_summary,
                    )

                    agent_delta = compute_usage_delta(
                        entry_snapshot, get_request_usage_summary()
                    )
                    log_request_usage_summary(
                        agent_name="changer",
                        context_id=context_id,
                        usage_override=agent_delta,
                    )
                    logger.info(
                        "agent.finished",
                        extra={
                            "context_id": context_id,
                            "agent_name": "changer",
                            "status": status,
                            "agent_output": response[:500],
                            "response_length": len(response),
                            "llm_call_count": llm_call_count,
                            "tool_call_count": len(tools_invoked),
                        },
                    )
                    if invocation_span is not None:
                        invocation_span.set_attribute("agent.name", "changer")
                        invocation_span.set_attribute(
                            "response.length", str(len(response))
                        )
                        invocation_span.set_attribute(
                            "agent.call_count", str(llm_call_count)
                        )
                        invocation_span.set_attribute(
                            "tool.call_count", str(len(tools_invoked))
                        )
                    _changer_attrs_set = True
                    return response
                except Exception:
                    if invocation_span is not None and not _changer_attrs_set:
                        invocation_span.set_attribute("response.length", "0")
                        invocation_span.set_attribute("agent.call_count", "0")
                        invocation_span.set_attribute("tool.call_count", "0")
                    raise
        except Exception as exc:
            logger.error(
                "agent.error",
                extra={
                    "context_id": context_id,
                    "agent_name": "changer",
                    "error": str(exc),
                },
                exc_info=True,
            )
            raise
        finally:
            try:
                await self._checkpointer.flush(context_id)
            except Exception:
                logger.warning("checkpointer.flush_failed", exc_info=True)
            try:
                self._context_id.reset(context_token)
            except ValueError:
                pass
