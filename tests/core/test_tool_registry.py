from __future__ import annotations

from langchain_core.tools import BaseTool, tool

from app.core.tool_registry import build_tools


def _make_tool(name: str) -> BaseTool:
    @tool
    def dummy() -> str:
        """Dummy tool."""
        return name

    dummy.name = name
    return dummy


class TestBuildToolsEmptyProviders:
    def test_returns_empty_list(self) -> None:
        result = build_tools((), agent_name="x")

        assert result == []

    def test_return_type_is_list(self) -> None:
        result = build_tools((), agent_name="x")

        assert isinstance(result, list)


class TestBuildToolsPassesAgentName:
    def test_provider_receives_agent_name(self) -> None:
        captured: list[str] = []

        def spy_provider(*, agent_name: str) -> tuple[BaseTool, ...]:
            captured.append(agent_name)
            return ()

        build_tools((spy_provider,), agent_name="test-agent")

        assert captured == ["test-agent"]


class TestBuildToolsConcatenatesInOrder:
    def test_tools_in_provider_order(self) -> None:
        tool_a = _make_tool("alpha")
        tool_b = _make_tool("bravo")
        tool_c = _make_tool("charlie")

        def provider_one(*, agent_name: str) -> tuple[BaseTool, ...]:
            return (tool_a, tool_b)

        def provider_two(*, agent_name: str) -> tuple[BaseTool, ...]:
            return (tool_c,)

        result = build_tools((provider_one, provider_two), agent_name="any")

        assert [t.name for t in result] == ["alpha", "bravo", "charlie"]


class TestBuildToolsReturnsList:
    def test_result_is_list_not_tuple(self) -> None:
        tool_a = _make_tool("alpha")

        def provider(*, agent_name: str) -> tuple[BaseTool, ...]:
            return (tool_a,)

        result = build_tools((provider,), agent_name="any")

        assert type(result) is list
