from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from app.common.utils.providers import create_common_tool_provider
from app.providers.mcp.client import McpClient


class TestCommonProviderReturnsThreeTools:
    def test_returns_three_tools(self) -> None:
        loader = MagicMock()
        provider = create_common_tool_provider(loader)

        tools = provider(agent_name="test")

        assert len(tools) == 3

    def test_tool_names(self) -> None:
        loader = MagicMock()
        provider = create_common_tool_provider(loader)

        tools = provider(agent_name="test")

        assert [t.name for t in tools] == [
            "load_skill_body",
            "load_skill_reference",
            "run_python_sandbox",
        ]


class TestCommonProviderWithInstrumentBackend:
    def test_returns_four_tools_with_instrument_backend(self) -> None:
        loader = MagicMock()
        backend = MagicMock()
        provider = create_common_tool_provider(loader, instrument_read_backend=backend)

        tools = provider(agent_name="test")

        assert len(tools) == 4

    def test_fourth_tool_is_fetch_instrument_details(self) -> None:
        loader = MagicMock()
        backend = MagicMock()
        provider = create_common_tool_provider(loader, instrument_read_backend=backend)

        tools = provider(agent_name="test")

        assert tools[3].name == "fetch_instrument_details"

    def test_enforcer_passed_to_instrument_details_tool(self) -> None:
        loader = MagicMock()
        backend = MagicMock()
        enforcer = MagicMock()
        provider = create_common_tool_provider(
            loader, enforcer=enforcer, instrument_read_backend=backend
        )

        tools = provider(agent_name="test")

        assert len(tools) == 4
        assert tools[3].name == "fetch_instrument_details"


class TestCommonProviderDoesNotConstructQueryInstrumentDataFacade:
    """Stage 4: query_instrument_data facade is retired. The legacy
    mcp_client / mcp_tool_schemas kwargs are gone from the signature;
    V4 first-class tools flow through mcp_langchain_tools only.
    """

    def test_signature_rejects_legacy_mcp_client_kwarg(self) -> None:
        loader = MagicMock()

        with pytest.raises(TypeError, match="mcp_client"):
            create_common_tool_provider(loader, mcp_client=AsyncMock(spec=McpClient))

    def test_signature_rejects_legacy_mcp_tool_schemas_kwarg(self) -> None:
        loader = MagicMock()

        with pytest.raises(TypeError, match="mcp_tool_schemas"):
            create_common_tool_provider(loader, mcp_tool_schemas=())

    def test_default_provider_does_not_include_facade(self) -> None:
        loader = MagicMock()
        provider = create_common_tool_provider(loader)
        tools = provider(agent_name="test")

        assert "query_instrument_data" not in [t.name for t in tools]


class TestCommonProviderWithMcpLangchainTools:
    """First-class MCP tools (Stage 4: all agents path) appended after base + utility tools."""

    def _fake_mcp_tool(self, name: str) -> StructuredTool:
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

    def test_returns_base_plus_mcp_tools(self) -> None:
        loader = MagicMock()
        mcp_tools = (
            self._fake_mcp_tool("mcp_TreaFinMCP_V2_list_x"),
            self._fake_mcp_tool("mcp_TreaFinMCP_V2_get_metadata_y"),
        )
        provider = create_common_tool_provider(loader, mcp_langchain_tools=mcp_tools)

        tools = provider(agent_name="proposal")

        assert len(tools) == 5
        assert [t.name for t in tools] == [
            "load_skill_body",
            "load_skill_reference",
            "run_python_sandbox",
            "mcp_TreaFinMCP_V2_list_x",
            "mcp_TreaFinMCP_V2_get_metadata_y",
        ]

    def test_mcp_langchain_tools_with_backend_skips_fetch_fallback(self) -> None:
        """When mcp_langchain_tools is non-empty the instrument_read_backend
        fallback (fetch_instrument_details) is skipped — V4 first-class
        tools take over read concerns. This avoids dual-track duplication.
        """
        loader = MagicMock()
        backend = MagicMock()
        mcp_tools = (
            self._fake_mcp_tool("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details"),
        )

        provider = create_common_tool_provider(
            loader,
            instrument_read_backend=backend,
            mcp_langchain_tools=mcp_tools,
        )
        tools = provider(agent_name="changer")
        names = [t.name for t in tools]

        assert "fetch_instrument_details" not in names
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in names
        assert "query_instrument_data" not in names

    def test_default_empty_tuple_does_not_change_existing_behavior(self) -> None:
        loader = MagicMock()
        provider = create_common_tool_provider(loader, mcp_langchain_tools=())

        tools = provider(agent_name="test")

        assert len(tools) == 3
