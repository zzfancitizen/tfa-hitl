from __future__ import annotations

from unittest.mock import MagicMock, patch

from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from app.proposal.agent import ProposalAgent


def _fake_mcp_tool(name: str) -> StructuredTool:
    async def _noop() -> str:
        return "{}"

    class _NoArgs(BaseModel):
        pass

    return StructuredTool.from_function(
        coroutine=_noop,
        name=name,
        description=f"Stub for {name}",
        args_schema=_NoArgs,
    )


class TestProposalAgentExposesMcpFirstClassTools:
    """When the resolved data-access plugin exposes ``mcp_langchain_tools()``,
    the proposal agent must register those tools alongside its base set."""

    def test_proposal_includes_mcp_first_class_tools(self) -> None:
        fake_dap = MagicMock()
        fake_dap.mcp_langchain_tools.return_value = (
            _fake_mcp_tool("mcp_TreaFinMCP_V2_list_Financial_Transaction"),
        )
        with patch(
            "app.plugins.resolver.resolve_data_access_plugin",
            return_value=fake_dap,
        ):
            agent = ProposalAgent(llm=MagicMock(), backend=MagicMock())

        names = {t.name for t in agent.tools}
        assert "mcp_TreaFinMCP_V2_list_Financial_Transaction" in names

    def test_proposal_works_when_dap_does_not_expose_method(self) -> None:
        """If the resolved plugin lacks ``mcp_langchain_tools`` (e.g. stub or
        odata-direct path), the agent still constructs without error."""
        fake_dap = MagicMock(
            spec=[
                "create_proposal_backend",
                "create_instrument_read_backend",
            ]
        )
        fake_dap.create_instrument_read_backend.return_value = MagicMock()
        with patch(
            "app.plugins.resolver.resolve_data_access_plugin",
            return_value=fake_dap,
        ):
            agent = ProposalAgent(llm=MagicMock(), backend=MagicMock())

        names = {t.name for t in agent.tools}
        assert not any(name.startswith("mcp_TreaFinMCP_V2_") for name in names)
