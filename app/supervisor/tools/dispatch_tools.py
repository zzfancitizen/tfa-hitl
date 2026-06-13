from __future__ import annotations

import json
import logging
from typing import Callable, Literal

from langchain_core.tools import BaseTool, tool

from app.common.types import CaseContext, DispatchPlan
from app.supervisor.dispatch_contract import DispatchBackend

logger = logging.getLogger(__name__)

TargetAgent = Literal["proposal", "changer"]


def create_dispatch_to_specialist_tool(
    dispatch_backend: DispatchBackend,
    context_id_provider: Callable[[], str],
    *,
    case_context_provider: Callable[[], CaseContext | None] = lambda: None,
    agent_name: str = "",
) -> BaseTool:
    @tool
    async def dispatch_to_specialist(
        target_agent_name: Literal["proposal", "changer"],
        normalized_user_request: str,
    ) -> str:
        """Dispatch the user's request to a specialist agent (proposal or changer).

        This is the supervisor's only path to specialist agents. Use it for both
        fresh requests and follow-ups about prior specialist results — always pass
        the target agent explicitly and put every relevant parameter (deal numbers,
        prior selections, amounts, dates, etc.) into ``normalized_user_request`` so
        the specialist has full context. Dispatch is stateless from the
        specialist's point of view; it sees only what you put in this string.
        """

        context_id = context_id_provider()
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "dispatch_to_specialist",
                "tool_input": target_agent_name,
                "context_id": context_id,
            },
        )
        plan = DispatchPlan(
            target_agent_name=target_agent_name,
            reason_for_dispatch="dispatch to specialist",
            normalized_user_request=normalized_user_request,
            context_id=context_id,
            case_context=case_context_provider(),
        )
        try:
            preview = await dispatch_backend.prepare(plan)
        except Exception as exc:
            logger.error(
                "tool.error",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "dispatch_to_specialist",
                    "error": str(exc)[:500],
                },
            )
            return f"Error: {exc}"
        result = json.dumps(
            {
                "dispatch_plan": plan.model_dump(),
                "preview": preview,
            },
            indent=2,
            sort_keys=True,
        )
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "dispatch_to_specialist",
                "tool_output": result[:500],
                "success": True,
            },
        )
        return result

    return dispatch_to_specialist
