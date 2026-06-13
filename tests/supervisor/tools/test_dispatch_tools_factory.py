from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest


def _make_dispatch_backend(preview: str = "Dispatch plan prepared.") -> MagicMock:
    backend = MagicMock()
    backend.prepare = AsyncMock(return_value=preview)
    return backend


def _context_id_provider(context_id: str = "ctx-001") -> MagicMock:
    return MagicMock(return_value=context_id)


class TestCreateDispatchToSpecialistTool:
    def test_target_agent_name_schema_has_enum(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        tool = create_dispatch_to_specialist_tool(
            _make_dispatch_backend(),
            _context_id_provider(),
        )
        schema = tool.args_schema.model_json_schema()
        target_prop = schema["properties"]["target_agent_name"]
        assert target_prop["enum"] == ["proposal", "changer"]

    def test_returns_tool_with_correct_name(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        tool = create_dispatch_to_specialist_tool(
            _make_dispatch_backend(),
            _context_id_provider(),
        )
        assert tool.name == "dispatch_to_specialist"

    @pytest.mark.asyncio
    async def test_successful_dispatch_returns_json_with_plan_and_preview(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        tool = create_dispatch_to_specialist_tool(
            _make_dispatch_backend(preview="Ready to dispatch."),
            _context_id_provider("ctx-abc"),
        )

        result = await tool.ainvoke(
            {
                "target_agent_name": "proposal",
                "normalized_user_request": "Increase amount for deal 123.",
            }
        )

        parsed = json.loads(result)
        assert "dispatch_plan" in parsed
        assert "preview" in parsed
        assert parsed["preview"] == "Ready to dispatch."
        assert parsed["dispatch_plan"]["target_agent_name"] == "proposal"
        assert (
            parsed["dispatch_plan"]["normalized_user_request"]
            == "Increase amount for deal 123."
        )

    @pytest.mark.asyncio
    async def test_case_context_included_in_plan_when_provided(self) -> None:
        from app.common.types import CaseContext
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        case_ctx = CaseContext(fields={"companyCode": "1010"})
        tool = create_dispatch_to_specialist_tool(
            _make_dispatch_backend(),
            _context_id_provider("ctx-001"),
            case_context_provider=lambda: case_ctx,
        )

        result = await tool.ainvoke(
            {
                "target_agent_name": "proposal",
                "normalized_user_request": "Increase deal 789.",
            }
        )

        parsed = json.loads(result)
        assert parsed["dispatch_plan"]["case_context"] is not None

    @pytest.mark.asyncio
    async def test_backend_exception_returns_error_string(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        backend = _make_dispatch_backend()
        backend.prepare = AsyncMock(side_effect=RuntimeError("backend failure"))
        tool = create_dispatch_to_specialist_tool(
            backend,
            _context_id_provider(),
        )

        result = await tool.ainvoke(
            {
                "target_agent_name": "proposal",
                "normalized_user_request": "request",
            }
        )

        assert "Error" in result
        assert "backend failure" in result
