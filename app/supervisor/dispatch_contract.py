from __future__ import annotations

import logging
from typing import Awaitable, Callable, Protocol

from app.common.types import CaseContext, DispatchPlan

logger = logging.getLogger(__name__)

AgentRunCallable = Callable[[str, str, CaseContext | None], Awaitable[str]]


class DispatchBackend(Protocol):
    """Future interface for handing work to specialist agents."""

    async def prepare(self, plan: DispatchPlan) -> str:
        """Prepare a dispatch action and return a user-facing preview."""


class NoopDispatchBackend:
    """Phase 1 backend that records intent without calling another agent."""

    async def prepare(self, plan: DispatchPlan) -> str:
        return (
            "Dispatch plan prepared for future specialist routing:\n"
            f"- target_agent_name: {plan.target_agent_name}\n"
            f"- reason_for_dispatch: {plan.reason_for_dispatch}\n"
            f"- normalized_user_request: {plan.normalized_user_request}\n"
            f"- context_id: {plan.context_id}\n"
            "Phase 1 keeps this as a supervisor-side preview and does not execute "
            "a remote or in-process sub-agent yet."
        )


class InProcessDispatchBackend:
    """Routes dispatch plans to registered in-process agent callables.

    Known targets are called directly as async Python functions.
    Unknown targets raise ValueError — the supervisor must not dispatch
    to unregistered agents.
    """

    def __init__(self, routes: dict[str, AgentRunCallable]) -> None:
        self._routes = routes

    async def prepare(self, plan: DispatchPlan) -> str:
        callable_ = self._routes.get(plan.target_agent_name)
        if callable_ is None:
            available = ", ".join(sorted(self._routes.keys())) or "(none)"
            raise ValueError(
                f"No registered route for target '{plan.target_agent_name}'. "
                f"Available routes: {available}."
            )
        logger.info(
            "dispatch.send",
            extra={
                "source_agent": "supervisor",
                "target_agent": plan.target_agent_name,
                "context_id": plan.context_id,
                "request": plan.normalized_user_request[:500],
            },
        )
        from app.core.observability import track_operation

        async with track_operation(
            "dispatch",
            context_id=plan.context_id,
            target_agent=plan.target_agent_name,
        ):
            result = await callable_(
                plan.normalized_user_request, plan.context_id, plan.case_context
            )
        logger.info(
            "dispatch.receive",
            extra={
                "source_agent": "supervisor",
                "target_agent": plan.target_agent_name,
                "context_id": plan.context_id,
                "response": result[:500] if result else "",
            },
        )
        return result
