from __future__ import annotations

from unittest.mock import MagicMock

from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from app.changer.backend import StubChangerBackend
from app.common.backend import InstrumentReadBackend
from app.plugins.contracts import DataAccessPlugin
from app.proposal.backend import StubProposalBackend
from app.supervisor.dispatch_contract import NoopDispatchBackend
from app.supervisor.agent import SupervisorAgent


class _StubInstrumentReadBackend(InstrumentReadBackend):
    """Minimal stub that satisfies the InstrumentReadBackend protocol."""

    async def fetch_instrument_details(  # type: ignore[override]
        self,
        *,
        company_code: str,
        financial_transaction: str,
        key_date: str = "",
    ) -> list[dict[str, str]]:
        return []


def _fake_v4_tool(name: str) -> StructuredTool:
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


class _StubDataAccessPluginWithV4Tools:
    """Stub DataAccessPlugin that exposes V4 first-class langchain tools.

    Stage 4 invariant: changer + supervisor agents pull mcp_langchain_tools
    from the data-access plugin so V4 first-class read tools become
    addressable to the LLM directly (replacing the query_instrument_data
    facade).
    """

    def __init__(self) -> None:
        self._lc_tools = (
            _fake_v4_tool("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details"),
            _fake_v4_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            _fake_v4_tool("mcp_TreaFinMCP_V2_list_Financial_Transaction"),
        )

    def create_proposal_backend(self):
        return StubProposalBackend()

    def create_changer_backend(self):
        return StubChangerBackend()

    def create_instrument_read_backend(self):
        return _StubInstrumentReadBackend()

    def mcp_langchain_tools(self) -> tuple[StructuredTool, ...]:
        return self._lc_tools


class TestSupervisorBuildToolsCount:
    def test_returns_six_tools(self) -> None:
        agent = SupervisorAgent(
            llm=MagicMock(),
            dispatch_backend=NoopDispatchBackend(),
        )

        assert len(agent.tools) == 6

    def test_tool_names_include_fetch_instrument_details(self) -> None:
        agent = SupervisorAgent(
            llm=MagicMock(),
            dispatch_backend=NoopDispatchBackend(),
        )

        names = [t.name for t in agent.tools]
        assert names == [
            "load_skill_body",
            "load_skill_reference",
            "run_python_sandbox",
            "fetch_instrument_details",
            "dispatch_to_specialist",
            "update_case_context",
        ]


class TestSupervisorReceivesV4FirstClassTools:
    """Stage 7 C2: supervisor is now a pure dispatcher. The MCP read
    tools (V4 reads + V2 list) are filtered OUT of supervisor's tool
    list per ``config/agent_tool_exposure.yaml``. supervisor must
    dispatch read queries to proposal or changer.

    Pre-Stage 7: supervisor saw the same MCP tool tuple as proposal
    and changer (Stage 4 design). Stage 7 C2 introduced agent-level
    filtering to enforce the dispatcher boundary.
    """

    def _make_agent(self) -> SupervisorAgent:
        plugin = _StubDataAccessPluginWithV4Tools()
        # Conform to DataAccessPlugin Protocol via duck-typing
        assert isinstance(plugin, DataAccessPlugin)
        return SupervisorAgent(
            llm=MagicMock(),
            dispatch_backend=NoopDispatchBackend(),
            data_access_plugin=plugin,
        )

    def test_v4_get_details_tool_filtered_out(self) -> None:
        agent = self._make_agent()
        names = [t.name for t in agent.tools]

        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" not in names

    def test_v4_metadata_tool_filtered_out(self) -> None:
        agent = self._make_agent()
        names = [t.name for t in agent.tools]

        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" not in names

    def test_v2_list_tool_filtered_out(self) -> None:
        agent = self._make_agent()
        names = [t.name for t in agent.tools]

        assert "mcp_TreaFinMCP_V2_list_Financial_Transaction" not in names

    def test_facade_absent(self) -> None:
        agent = self._make_agent()
        names = [t.name for t in agent.tools]

        assert "query_instrument_data" not in names

    def test_dispatch_tools_still_present(self) -> None:
        """Stage 7 C2 only filters MCP tools; supervisor's own dispatch
        tools remain."""
        agent = self._make_agent()
        names = [t.name for t in agent.tools]

        assert "dispatch_to_specialist" in names
        assert "update_case_context" in names
