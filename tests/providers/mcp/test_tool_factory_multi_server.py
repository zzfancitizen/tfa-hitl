from __future__ import annotations

from unittest.mock import AsyncMock

from app.providers.mcp.tool_factory import build_mcp_langchain_tools
from app.providers.mcp.tool_schema import McpToolSchema


def _list_schema() -> McpToolSchema:
    return McpToolSchema(
        name="list_X",
        description="A list tool that two servers may both expose.",
        input_schema={
            "type": "object",
            "required": [],
            "properties": {"q": {"type": "string"}},
        },
    )


def _metadata_schema() -> McpToolSchema:
    return McpToolSchema(
        name="get_metadata_sap_self",
        description="Server metadata.",
        input_schema={
            "type": "object",
            "required": [],
            "properties": {},
        },
    )


class TestMultiServerToolNamesDoNotCollide:
    """When two MCP servers expose tools with the same underlying name
    (e.g. both have ``list_X``), the prefix ``mcp_<server>_<tool>``
    must keep them addressable as distinct LangChain tools.
    """

    def test_same_tool_name_in_two_servers_yields_distinct_prefixed_names(
        self,
    ) -> None:
        client_v2 = AsyncMock()
        client_v4 = AsyncMock()

        v2_tools = build_mcp_langchain_tools(
            client=client_v2,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        v4_tools = build_mcp_langchain_tools(
            client=client_v4,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V4",
        )

        assert v2_tools[0].name == "mcp_TreaFinMCP_V2_list_X"
        assert v4_tools[0].name == "mcp_TreaFinMCP_V4_list_X"
        assert v2_tools[0].name != v4_tools[0].name

    def test_metadata_tools_from_two_servers_are_distinct(self) -> None:
        # In production V2 has get_metadata_c_fintransactionmanage_cds and V4
        # has get_metadata_sap_self. They differ at the tool level too, but
        # this test guards against future homogenization that would make the
        # MCP server name the only discriminator.
        client_v2 = AsyncMock()
        client_v4 = AsyncMock()

        v2_tools = build_mcp_langchain_tools(
            client=client_v2,
            schemas=(_metadata_schema(),),
            server_name="TreaFinMCP_V2",
        )
        v4_tools = build_mcp_langchain_tools(
            client=client_v4,
            schemas=(_metadata_schema(),),
            server_name="TreaFinMCP_V4",
        )

        assert v2_tools[0].name == "mcp_TreaFinMCP_V2_get_metadata_sap_self"
        assert v4_tools[0].name == "mcp_TreaFinMCP_V4_get_metadata_sap_self"
        assert v2_tools[0].name != v4_tools[0].name

    def test_union_of_two_servers_has_no_duplicate_names(self) -> None:
        client_v2 = AsyncMock()
        client_v4 = AsyncMock()

        all_tools = (
            *build_mcp_langchain_tools(
                client=client_v2,
                schemas=(_list_schema(), _metadata_schema()),
                server_name="TreaFinMCP_V2",
            ),
            *build_mcp_langchain_tools(
                client=client_v4,
                schemas=(_list_schema(), _metadata_schema()),
                server_name="TreaFinMCP_V4",
            ),
        )

        names = [t.name for t in all_tools]
        assert len(names) == len(set(names))


class TestMcpServersConfigInclude:
    """Stage 5: V4 include is read-only. All V4 write tools
    (create_MainFlow, action_Terminate) are wrapper-orchestrated through
    McpClient.call_tool transport and are NOT exposed to the LLM. The
    application-level source of truth for LLM-facing tool exposure is
    config/mcp_servers.yaml.
    """

    def _load_overrides(self):
        from pathlib import Path

        from app.providers.mcp.config import load_mcp_overrides

        repo_root = Path(__file__).resolve().parents[3]
        return load_mcp_overrides(repo_root / "config" / "mcp_servers.yaml")

    def test_v4_include_excludes_create_main_flow(self) -> None:
        """Stage 5: write path is wrapper-orchestrated; LLM never sees
        create_MainFlow as a first-class MCP tool."""
        overrides = self._load_overrides()
        assert "TreaFinMCP_V4" in overrides
        v4 = overrides["TreaFinMCP_V4"]
        assert "create_MainFlow" not in v4.include

    def test_v4_include_excludes_action_terminate(self) -> None:
        overrides = self._load_overrides()
        v4 = overrides["TreaFinMCP_V4"]
        assert "action_Terminate" not in v4.include

    def test_v4_include_keeps_read_tools(self) -> None:
        overrides = self._load_overrides()
        v4 = overrides["TreaFinMCP_V4"]
        assert "get_metadata_sap_self" in v4.include
        assert "get_InterestRateInstrument_Details" in v4.include
        assert "list_MainFlow" in v4.include

    def test_v4_include_is_read_only(self) -> None:
        """Stage 5: V4 include contains only read tools — no write tools."""
        overrides = self._load_overrides()
        v4 = overrides["TreaFinMCP_V4"]
        assert v4.include == (
            "get_metadata_sap_self",
            "get_InterestRateInstrument_Details",
            "list_MainFlow",
        )

    def test_v2_explicit_include_present(self) -> None:
        overrides = self._load_overrides()
        assert "TreaFinMCP_V2" in overrides
        v2 = overrides["TreaFinMCP_V2"]
        assert len(v2.include) > 0

    def test_v2_include_excludes_create_main_flow(self) -> None:
        """V4 owns create_MainFlow now; V2 createMainFlow stays hidden."""
        overrides = self._load_overrides()
        v2 = overrides["TreaFinMCP_V2"]
        assert "createMainFlow" not in v2.include

    def test_v2_include_keeps_terminate_path(self) -> None:
        """Stage 6: V2 backend-internal tools have been retired. Only
        list_Financial_Transaction (LLM-facing multi-deal lookup) remains
        in V2 include.
        """
        overrides = self._load_overrides()
        v2 = overrides["TreaFinMCP_V2"]
        assert "fetchInstrumentDetailsOrCsrfToken" not in v2.include
        assert "terminateInstrument" not in v2.include
        assert "get_InterestRateInstrument_for_sap_self" not in v2.include
        assert "fetchTransactionManageDetails" not in v2.include

    def test_v2_include_keeps_list_and_metadata(self) -> None:
        overrides = self._load_overrides()
        v2 = overrides["TreaFinMCP_V2"]
        assert "list_Financial_Transaction" in v2.include
        assert v2.include == ("list_Financial_Transaction",)
