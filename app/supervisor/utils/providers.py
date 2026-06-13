from __future__ import annotations

from typing import Callable

from langchain_core.tools import BaseTool

from app.common.types import CaseContext
from app.supervisor.dispatch_contract import DispatchBackend
from app.supervisor.tools.dispatch_tools import create_dispatch_to_specialist_tool
from app.core.tool_registry import ToolProvider


def create_supervisor_tool_provider(
    dispatch_backend: DispatchBackend,
    context_id_provider: Callable[[], str],
    *,
    case_context_provider: Callable[[], CaseContext | None] = lambda: None,
) -> ToolProvider:
    def provide(*, agent_name: str) -> tuple[BaseTool, ...]:
        return (
            create_dispatch_to_specialist_tool(
                dispatch_backend,
                context_id_provider,
                case_context_provider=case_context_provider,
                agent_name=agent_name,
            ),
        )

    return provide
