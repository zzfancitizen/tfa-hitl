from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from langchain_core.tools import BaseTool

from app.providers.mcp.tool_factory import build_mcp_langchain_tools, normalize_name
from app.providers.mcp.tool_schema import McpToolSchema


def _list_schema() -> McpToolSchema:
    return McpToolSchema(
        name="list_Financial_Transaction",
        description="Retrieve a list of entities. Supports OData $filter, $orderby, etc.",
        input_schema={
            "type": "object",
            "required": ["p_keydate"],
            "properties": {
                "p_keydate": {"type": "string", "description": "Required key date"},
                "filter": {"type": "string", "description": "OData filter"},
                "orderby": {"type": "string", "description": "OData orderby"},
                "inlinecount": {
                    "type": "string",
                    "enum": ["allpages", "none"],
                },
            },
        },
    )


def _metadata_schema() -> McpToolSchema:
    return McpToolSchema(
        name="get_metadata_MFT",
        description="Get metadata XML.",
        input_schema={
            "type": "object",
            "required": [],
            "properties": {
                "entityName": {"type": "string"},
            },
        },
    )


class TestNormalizeName:
    def test_replaces_hyphens(self) -> None:
        assert normalize_name("foo-bar") == "foo_bar"

    def test_replaces_dots(self) -> None:
        assert normalize_name("a.b.c") == "a_b_c"

    def test_passthrough_for_clean_name(self) -> None:
        assert (
            normalize_name("list_C_FinTransactionManage")
            == "list_C_FinTransactionManage"
        )


class TestBuildMcpLangchainTools:
    def test_returns_one_tool_per_schema(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(), _metadata_schema()),
            server_name="TreaFinMCP_V2",
        )
        assert len(tools) == 2
        assert all(isinstance(t, BaseTool) for t in tools)

    def test_tool_name_uses_mcp_server_tool_pattern(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        assert tools[0].name == "mcp_TreaFinMCP_V2_list_Financial_Transaction"

    def test_normalizes_hyphens_in_server_name(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="Trea-Fin.MCP",
        )
        assert tools[0].name.startswith("mcp_Trea_Fin_MCP_")

    def test_tool_description_passes_through(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        assert "OData $filter" in tools[0].description

    def test_args_schema_includes_all_properties(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        fields = tools[0].args_schema.model_fields
        assert set(fields.keys()) == {"p_keydate", "filter", "orderby", "inlinecount"}

    def test_required_fields_have_no_default(self) -> None:
        client = AsyncMock()
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        fields = tools[0].args_schema.model_fields
        assert fields["p_keydate"].is_required()
        assert not fields["filter"].is_required()

    @pytest.mark.asyncio
    async def test_handler_calls_client_with_original_tool_name(self) -> None:
        client = AsyncMock()
        client.call_tool.return_value = '{"d":{"results":[]}}'
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        result = await tools[0].ainvoke(
            {
                "p_keydate": "2026-05-18T00:00:00",
                "filter": "CompanyCode eq '1010'",
                "orderby": "TermEndDate asc",
                "inlinecount": "allpages",
            }
        )
        client.call_tool.assert_awaited_once()
        call_args = client.call_tool.await_args
        assert call_args.args[0] == "list_Financial_Transaction"
        passed_args = call_args.args[1]
        assert passed_args["p_keydate"] == "2026-05-18T00:00:00"
        assert passed_args["filter"] == "CompanyCode eq '1010'"
        assert result == '{"d":{"results":[]}}'

    @pytest.mark.asyncio
    async def test_handler_drops_none_optional_args(self) -> None:
        client = AsyncMock()
        client.call_tool.return_value = '{"d":{"results":[]}}'
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(_list_schema(),),
            server_name="TreaFinMCP_V2",
        )
        await tools[0].ainvoke({"p_keydate": "2026-05-18T00:00:00"})
        passed_args: dict[str, Any] = client.call_tool.await_args.args[1]
        assert "p_keydate" in passed_args
        assert "filter" not in passed_args
        assert "orderby" not in passed_args

    def test_unknown_property_type_falls_back_to_str(self) -> None:
        client = AsyncMock()
        weird_schema = McpToolSchema(
            name="weird_tool",
            description="Has unusual schema",
            input_schema={
                "type": "object",
                "required": [],
                "properties": {
                    "complex": {"oneOf": [{"type": "string"}, {"type": "integer"}]},
                    "nested": {"type": "object"},
                },
            },
        )
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(weird_schema,),
            server_name="TreaFinMCP_V2",
        )
        fields = tools[0].args_schema.model_fields
        assert "complex" in fields
        assert "nested" in fields

    def test_empty_input_schema_produces_no_arg_tool(self) -> None:
        client = AsyncMock()
        empty_schema = McpToolSchema(
            name="ping",
            description="Ping",
            input_schema={"type": "object", "properties": {}},
        )
        tools = build_mcp_langchain_tools(
            client=client,
            schemas=(empty_schema,),
            server_name="TreaFinMCP_V2",
        )
        assert tools[0].args_schema.model_fields == {}
