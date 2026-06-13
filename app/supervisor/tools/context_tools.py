from __future__ import annotations

import json
import logging
from typing import Callable

from langchain_core.tools import BaseTool, tool

from app.common.types import CaseContext

logger = logging.getLogger(__name__)


def create_update_case_context_tool(
    *,
    context_getter: Callable[[], CaseContext | None],
    context_setter: Callable[[CaseContext], None],
    agent_name: str = "",
) -> BaseTool:
    @tool
    async def update_case_context(
        updates: dict[str, str],
    ) -> str:
        """Update the business case context with extracted parameters.

        Pass a dict of key-value pairs to persist. Keys are arbitrary
        business parameter names; values are strings. Empty-string values
        are ignored. Existing keys not present in updates are retained.
        """
        provided = {k: v for k, v in updates.items() if v}
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "update_case_context",
                "tool_input": str(provided)[:500],
            },
        )
        current = context_getter() or CaseContext()
        merged = {**current.fields, **provided}
        updated = CaseContext(fields=merged)
        context_setter(updated)
        result = json.dumps(
            {"status": "updated", "case_context": dict(updated.fields)},
            indent=2,
            sort_keys=True,
        )
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "update_case_context",
                "tool_output": result[:500],
                "success": True,
            },
        )
        return result

    return update_case_context
