from __future__ import annotations

from unittest.mock import MagicMock

from app.proposal.agent import ProposalAgent


class TestProposalBuildToolsCount:
    """After migrating to first-class MCP tools, the proposal agent's base
    tool set is 4 (skill body, skill reference, sandbox, fetch_instrument_details).
    First-class MCP tools are appended only when the resolved data-access plugin
    exposes ``mcp_langchain_tools()``; the default stub plugin does not."""

    def test_returns_four_base_tools(self) -> None:
        agent = ProposalAgent(
            llm=MagicMock(),
            backend=MagicMock(),
        )

        assert len(agent.tools) == 4

    def test_tool_names(self) -> None:
        agent = ProposalAgent(
            llm=MagicMock(),
            backend=MagicMock(),
        )

        names = [t.name for t in agent.tools]
        assert names == [
            "load_skill_body",
            "load_skill_reference",
            "run_python_sandbox",
            "fetch_instrument_details",
        ]
