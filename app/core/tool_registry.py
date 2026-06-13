from __future__ import annotations

from typing import Protocol, runtime_checkable

from langchain_core.tools import BaseTool


@runtime_checkable
class ToolProvider(Protocol):
    def __call__(self, *, agent_name: str) -> tuple[BaseTool, ...]: ...


def build_tools(
    providers: tuple[ToolProvider, ...],
    *,
    agent_name: str,
    disabled_tools: set[str] | None = None,
) -> list[BaseTool]:
    tools: list[BaseTool] = []
    for provider in providers:
        for tool in provider(agent_name=agent_name):
            if disabled_tools and tool.name in disabled_tools:
                continue
            tools.append(tool)
    return tools
