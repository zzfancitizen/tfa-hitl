from __future__ import annotations

import json
import logging
import re  # noqa: F401 — used by _AMOUNT_RE and _DATE_RE below
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool
    from langgraph.graph.state import CompiledStateGraph

from app.common.types import CaseContext
from app.common.utils.agent_tool_exposure import get_default_agent_tool_exposure
from app.proposal.backend import ProposalBackend
from app.proposal.prompts import ProposalPromptAssembler
from app.core.prompt_utils import format_case_context_preamble
from app.core.skill_loader import RuntimeSkillLoader

logger = logging.getLogger(__name__)


def _try_parse_as_proposal_response(raw: str) -> str:
    from typing import get_args

    from app.proposal.types import ProposalCase, ProposalResponse, ProposalStatus

    try:
        parsed = ProposalResponse.model_validate_json(raw)
        return parsed.model_dump_json()
    except (json.JSONDecodeError, ValueError):
        try:
            obj = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return json.dumps(
                {"status": "success", "proposalCase": "out_of_scope", "message": raw}
            )
        if (
            isinstance(obj, dict)
            and obj.get("status") in get_args(ProposalStatus)
            and obj.get("proposalCase") in get_args(ProposalCase)
        ):
            logger.warning(
                "proposal.parse.soft_fallback",
                extra={
                    "status": obj["status"],
                    "proposalCase": obj["proposalCase"],
                },
            )
            result: dict[str, object] = {
                "status": obj["status"],
                "proposalCase": obj["proposalCase"],
                "message": obj.get("message", ""),
                "ui_intent": obj.get("ui_intent", "message_only"),
            }
            if "proposalDetail" in obj:
                result["proposalDetail"] = obj["proposalDetail"]
            return json.dumps(result)
        if isinstance(obj, dict) and ("status" in obj or "proposalCase" in obj):
            logger.warning(
                "proposal.parse.invalid_structure",
                extra={
                    "status": obj.get("status"),
                    "proposalCase": obj.get("proposalCase"),
                },
            )
            return json.dumps(
                {
                    "status": "error",
                    "proposalCase": "out_of_scope",
                    "message": obj.get("message", raw),
                }
            )
        return json.dumps(
            {"status": "success", "proposalCase": "out_of_scope", "message": raw}
        )


_AMOUNT_RE = re.compile(
    r"(?:increase[_ ]?amount|amount[_ ]?increase|amount)"
    r"(?:\s+(?:is|of|=))?\s*[:=]?\s*([0-9][0-9,_.]*)",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _extract_param(text: str, *hints: str) -> str:
    """Best-effort extraction of amount or date from dispatch request text."""
    for hint in hints:
        if hint in ("amount", "increase_amount"):
            match = _AMOUNT_RE.search(text)
            if match:
                raw = match.group(1).replace(",", "").replace("_", "")
                return _normalize_amount(raw)
        if hint in ("date", "payment_date"):
            match = _DATE_RE.search(text)
            if match:
                return match.group(1)
    return ""


def _normalize_amount(raw: str) -> str:
    """Ensure amount matches AmountStr pattern (digits.2-decimals)."""
    from decimal import Decimal, InvalidOperation

    try:
        value = Decimal(raw)
        return f"{value:.2f}"
    except InvalidOperation:
        return ""


def _extract_param_with_fallback(
    *,
    request: str,
    case_context: CaseContext | None,
) -> tuple[str, str]:
    """Extract amount and date from request text, falling back to CaseContext."""
    increase_amount = _extract_param(request, "increase_amount", "amount")
    payment_date = _extract_param(request, "payment_date", "date")

    if case_context is not None:
        if not increase_amount and "amount" in case_context.fields:
            increase_amount = _normalize_amount(case_context.fields["amount"])
        if not payment_date and "payment_date" in case_context.fields:
            payment_date = case_context.fields["payment_date"]

    return increase_amount, payment_date


class ProposalAgent:
    """Specialist agent for SAP TRM instrument proposal generation."""

    def __init__(
        self,
        *,
        llm: BaseChatModel | None = None,
        skill_loader: RuntimeSkillLoader | None = None,
        backend: ProposalBackend | None = None,
        enforcer: object | None = None,
        memory_plugin: object | None = None,
        instrument_read_backend: object | None = None,
        memory_namespace: str = "",
    ) -> None:
        self._context_id: ContextVar[str] = ContextVar(
            "proposal_context_id", default=""
        )
        self._memory_namespace = memory_namespace
        self._enforcer = enforcer
        if self._enforcer is None:
            try:
                from app.guardrails.enforcer import Enforcer

                self._enforcer = Enforcer.from_yaml()
            except (FileNotFoundError, ValueError):
                logger.error("enforcer.init_failed", exc_info=True)
        self.skill_loader = skill_loader or self._build_skill_loader()
        if backend is not None:
            self.backend = backend
        else:
            from app.plugins.resolver import resolve_data_access_plugin

            self.backend = resolve_data_access_plugin().create_proposal_backend()
        if instrument_read_backend is not None:
            self._instrument_read_backend = instrument_read_backend
        else:
            from app.plugins.resolver import resolve_data_access_plugin

            resolved_plugin = resolve_data_access_plugin()
            self._instrument_read_backend = (
                resolved_plugin.create_instrument_read_backend()
            )
        from app.plugins.resolver import resolve_data_access_plugin as _resolve_dap

        dap = _resolve_dap()
        self._mcp_client = getattr(dap, "mcp_client", None)
        self._mcp_tool_schemas = getattr(dap, "mcp_tool_schemas", ())
        self._mcp_langchain_tools = (
            dap.mcp_langchain_tools() if hasattr(dap, "mcp_langchain_tools") else ()
        )
        self.prompt_assembler = ProposalPromptAssembler(
            self.skill_loader, enforcer=self._enforcer
        )
        self.tools = self._build_tools()
        self.system_prompt = self.prompt_assembler.build_system_prompt(tools=self.tools)
        from app.providers.llm.router import create_agent_llm

        self.llm = llm or create_agent_llm("proposal")
        if memory_plugin is None:
            from app.plugins.resolver import resolve_memory_plugin

            memory_plugin = resolve_memory_plugin()
        self._memory_plugin = memory_plugin
        self.graph = self._build_graph()
        self._checkpoint_eviction = self._memory_plugin.create_evictor(
            self._checkpointer
        )
        logger.info(
            "agent.ready",
            extra={
                "agent_name": "proposal",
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
            self._enforcer.disabled_skills_for("proposal")
            if isinstance(self._enforcer, Enforcer)
            else set()
        )
        loader.load_skill_roots(
            [
                ("proposal_local", app_dir / "skills"),
                ("shared", app_dir.parent / "common" / "skills"),
            ],
            disabled_skills=disabled,
        )
        return loader

    def _build_tools(self) -> list[BaseTool]:
        from app.common.utils.providers import create_common_tool_provider
        from app.core.tool_registry import build_tools

        from app.guardrails.enforcer import Enforcer

        disabled = (
            self._enforcer.disabled_tools_for("proposal")
            if isinstance(self._enforcer, Enforcer)
            else set()
        )
        return build_tools(
            (
                create_common_tool_provider(
                    self.skill_loader,
                    enforcer=self._enforcer,
                    instrument_read_backend=self._instrument_read_backend,
                    mcp_langchain_tools=self._mcp_langchain_tools,
                    agent_tool_exposure=get_default_agent_tool_exposure(),
                ),
            ),
            agent_name="proposal",
            disabled_tools=disabled,
        )

    def _build_graph(self) -> CompiledStateGraph:
        from langchain.agents import create_agent
        from langchain.agents.structured_output import ToolStrategy

        from app.core.message_trim import MessageTrimMiddleware
        from app.core.prompt_utils import build_cached_system_message
        from app.proposal.types import ProposalResponse

        self._checkpointer = self._memory_plugin.create_checkpointer(
            namespace=self._memory_namespace
        )
        return create_agent(
            model=self.llm,
            tools=self.tools,
            system_prompt=build_cached_system_message(self.system_prompt),
            response_format=ToolStrategy(ProposalResponse),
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
                "agent_name": "proposal",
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
                agent_name="proposal",
                conversation_id=context_id,
                attributes={"context_id": context_id},
                propagate=True,
            ) as invocation_span:
                if invocation_span is not None:
                    invocation_span.set_attribute("agent.name", "proposal")
                _proposal_attrs_set = False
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
                    prior_state = await self.graph.aget_state(config)
                    prior_count = len(prior_state.values.get("messages", []))
                    result = await self.graph.ainvoke({"messages": messages}, config)

                    all_messages = result.get("messages", [])
                    current_turn_messages = all_messages[prior_count:]
                    tools_invoked = [
                        msg.name
                        for msg in all_messages
                        if isinstance(msg, ToolMessage) and hasattr(msg, "name")
                    ]
                    from langchain_core.messages import AIMessage

                    llm_call_count = sum(
                        1 for msg in current_turn_messages if isinstance(msg, AIMessage)
                    )
                    logger.info(
                        "agent.tools_used",
                        extra={
                            "context_id": context_id,
                            "agent_name": "proposal",
                            "tools_invoked": tools_invoked,
                        },
                    )

                    structured = result.get("structured_response")
                    if structured is not None:
                        logger.info(
                            "proposal.structured_response",
                            extra={
                                "context_id": context_id,
                                "has_structured": True,
                                "status": getattr(structured, "status", ""),
                                "proposalCase": getattr(structured, "proposalCase", ""),
                                "ui_intent": getattr(structured, "ui_intent", ""),
                            },
                        )
                        status = getattr(structured, "status", "error")
                        if status == "success":
                            from app.proposal.response_builder import (
                                _extract_deals_from_mcp_result,
                                build_premature_proposal_response,
                                build_proposal_response,
                            )

                            deals = _extract_deals_from_mcp_result(
                                current_turn_messages
                            )
                            if deals is not None:
                                detected_case = getattr(
                                    structured, "proposalCase", "amount_increase"
                                )
                                logger.info(
                                    "proposal.build_response",
                                    extra={
                                        "context_id": context_id,
                                        "path": "structured+deals",
                                        "detected_case": detected_case,
                                        "ui_intent": getattr(
                                            structured, "ui_intent", ""
                                        ),
                                        "deal_count": len(deals),
                                    },
                                )
                                if detected_case == "premature":
                                    response = build_premature_proposal_response(
                                        deals=deals,
                                        structured=structured,
                                    )
                                else:
                                    increase_amount, payment_date = (
                                        _extract_param_with_fallback(
                                            request=request,
                                            case_context=case_context,
                                        )
                                    )
                                    response = build_proposal_response(
                                        deals=deals,
                                        increase_amount=increase_amount,
                                        payment_date=payment_date,
                                        structured=structured,
                                    )
                            else:
                                logger.info(
                                    "proposal.build_response",
                                    extra={
                                        "context_id": context_id,
                                        "path": "structured_no_deals",
                                        "ui_intent": getattr(
                                            structured, "ui_intent", ""
                                        ),
                                    },
                                )
                                response = structured.model_dump_json()
                        else:
                            logger.info(
                                "proposal.build_response",
                                extra={
                                    "context_id": context_id,
                                    "path": "structured_non_success",
                                    "status": status,
                                    "ui_intent": getattr(structured, "ui_intent", ""),
                                },
                            )
                            response = structured.model_dump_json()
                    else:
                        raw = result["messages"][-1].content
                        if isinstance(raw, list):
                            raw = "\n".join(str(item) for item in raw)
                        llm_text = str(raw)
                        logger.warning(
                            "proposal.structured_response",
                            extra={
                                "context_id": context_id,
                                "has_structured": False,
                                "path": "soft_fallback",
                                "raw_preview": llm_text[:300],
                            },
                        )
                        response = _try_parse_as_proposal_response(llm_text)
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
                        agent_name="proposal",
                        context_id=context_id,
                        usage_override=agent_delta,
                    )
                    logger.info(
                        "agent.finished",
                        extra={
                            "context_id": context_id,
                            "agent_name": "proposal",
                            "status": status,
                            "agent_output": response[:500],
                            "response_length": len(response),
                            "llm_call_count": llm_call_count,
                            "tool_call_count": len(tools_invoked),
                        },
                    )
                    if invocation_span is not None:
                        invocation_span.set_attribute(
                            "response.length", str(len(response))
                        )
                        invocation_span.set_attribute(
                            "agent.call_count", str(llm_call_count)
                        )
                        invocation_span.set_attribute(
                            "tool.call_count", str(len(tools_invoked))
                        )
                    _proposal_attrs_set = True
                    return response
                except Exception:
                    if invocation_span is not None and not _proposal_attrs_set:
                        invocation_span.set_attribute("response.length", "0")
                        invocation_span.set_attribute("agent.call_count", "0")
                        invocation_span.set_attribute("tool.call_count", "0")
                    raise
        except Exception as exc:
            logger.error(
                "agent.error",
                extra={
                    "context_id": context_id,
                    "agent_name": "proposal",
                    "error": str(exc),
                },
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
