from __future__ import annotations

from collections.abc import Callable

from langchain_core.tools import BaseTool

from app.changer.backend import ChangerBackend
from app.changer.hitl.store import PendingActionStore
from app.changer.tools.change_amount_increase_tool import (
    create_change_amount_increase_tool,
)
from app.changer.tools.premature_payment_tool import (
    create_premature_payment_tool,
)
from app.core.tool_registry import ToolProvider
from app.guardrails.enforcer import Enforcer


def create_changer_tool_provider(
    backend: ChangerBackend,
    *,
    enforcer: Enforcer | None = None,
    pending_action_store: PendingActionStore,
    context_id_provider: Callable[[], str],
) -> ToolProvider:
    def provide(*, agent_name: str) -> tuple[BaseTool, ...]:
        return (
            create_change_amount_increase_tool(
                backend,
                agent_name=agent_name,
                enforcer=enforcer,
                pending_action_store=pending_action_store,
                context_id_provider=context_id_provider,
            ),
            create_premature_payment_tool(
                backend,
                agent_name=agent_name,
                enforcer=enforcer,
                pending_action_store=pending_action_store,
                context_id_provider=context_id_provider,
            ),
        )

    return provide
