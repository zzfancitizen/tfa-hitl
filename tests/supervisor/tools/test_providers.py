from __future__ import annotations

from unittest.mock import MagicMock

from app.supervisor.utils.providers import create_supervisor_tool_provider


class TestSupervisorProviderReturnsSingleTool:
    def test_returns_one_tool(self) -> None:
        backend = MagicMock()
        context_id_provider = lambda: "ctx-1"
        provider = create_supervisor_tool_provider(backend, context_id_provider)

        tools = provider(agent_name="supervisor")

        assert len(tools) == 1

    def test_tool_names(self) -> None:
        backend = MagicMock()
        context_id_provider = lambda: "ctx-1"
        provider = create_supervisor_tool_provider(backend, context_id_provider)

        tools = provider(agent_name="supervisor")

        assert [t.name for t in tools] == ["dispatch_to_specialist"]
