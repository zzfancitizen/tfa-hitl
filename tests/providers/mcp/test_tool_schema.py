from __future__ import annotations

from app.providers.mcp.tool_schema import McpToolSchema, format_for_prompt


class TestMcpToolSchema:
    def test_frozen(self) -> None:
        schema = McpToolSchema(
            name="list_instruments",
            description="List instruments",
            input_schema={"type": "object", "properties": {}},
        )
        assert schema.name == "list_instruments"

    def test_stores_all_fields(self) -> None:
        props = {"filter": {"type": "string"}, "top": {"type": "integer"}}
        schema = McpToolSchema(
            name="list_items",
            description="Fetch items",
            input_schema={"type": "object", "properties": props},
        )
        assert schema.description == "Fetch items"
        assert schema.input_schema["properties"] == props


class TestFormatForPrompt:
    def _make_schemas(self) -> tuple[McpToolSchema, ...]:
        return (
            McpToolSchema(
                name="list_instruments",
                description="List interest rate instruments",
                input_schema={
                    "type": "object",
                    "properties": {"filter": {"type": "string"}},
                },
            ),
            McpToolSchema(
                name="update_flow",
                description="Update a main flow",
                input_schema={
                    "type": "object",
                    "properties": {"id": {"type": "string"}},
                },
            ),
            McpToolSchema(
                name="get_metadata",
                description="Get service metadata",
                input_schema={"type": "object", "properties": {}},
            ),
        )

    def test_formats_all_discovered_schemas(self) -> None:
        schemas = self._make_schemas()
        result = format_for_prompt(schemas)
        assert "list_instruments" in result
        assert "update_flow" in result
        assert "get_metadata" in result

    def test_includes_description_and_params(self) -> None:
        schemas = self._make_schemas()
        result = format_for_prompt(schemas)
        assert "List interest rate instruments" in result
        assert "filter" in result

    def test_empty_tuple_returns_empty_string(self) -> None:
        result = format_for_prompt(())
        assert result == ""
