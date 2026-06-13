from __future__ import annotations

import re

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field, create_model
from pydantic.fields import FieldInfo

from app.providers.mcp.client import McpClient
from app.providers.mcp.tool_schema import McpToolSchema

_NAME_NORMALIZER = re.compile(r"[-.]")

_TYPE_MAP: dict[str, type] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def normalize_name(value: str) -> str:
    return _NAME_NORMALIZER.sub("_", value)


def _resolve_field_type(prop_schema: dict[str, object]) -> type:
    declared = prop_schema.get("type")
    if isinstance(declared, str):
        return _TYPE_MAP.get(declared, str)
    return str


def _build_args_model(
    *, tool_name: str, input_schema: dict[str, object]
) -> type[BaseModel]:
    properties_raw = input_schema.get("properties") or {}
    required_raw = input_schema.get("required") or []
    required: set[str] = (
        {item for item in required_raw if isinstance(item, str)}
        if isinstance(required_raw, list)
        else set()
    )

    if not isinstance(properties_raw, dict) or not properties_raw:
        return create_model(f"{tool_name}_Args", __base__=BaseModel)

    field_definitions: dict[str, tuple[type, FieldInfo]] = {}
    for prop_name, prop_schema_raw in properties_raw.items():
        prop_schema: dict[str, object] = (
            prop_schema_raw if isinstance(prop_schema_raw, dict) else {}
        )
        field_type = _resolve_field_type(prop_schema)
        description_raw = prop_schema.get("description", "")
        description = description_raw if isinstance(description_raw, str) else ""
        if prop_name in required:
            field_definitions[prop_name] = (
                field_type,
                Field(..., description=description),
            )
        else:
            field_definitions[prop_name] = (
                field_type | None,
                Field(default=None, description=description),
            )

    return create_model(f"{tool_name}_Args", __base__=BaseModel, **field_definitions)


def _build_handler(client: McpClient, original_tool_name: str):
    async def _call(**kwargs: object) -> str:
        cleaned: dict[str, object] = {k: v for k, v in kwargs.items() if v is not None}
        return await client.call_tool(original_tool_name, cleaned)

    return _call


def build_mcp_langchain_tools(
    *,
    client: McpClient,
    schemas: tuple[McpToolSchema, ...],
    server_name: str,
) -> tuple[BaseTool, ...]:
    """Convert each MCP tool schema into a first-class LangChain BaseTool.

    Tool name format: ``mcp_<server_normalized>_<tool_normalized>`` where both
    halves have hyphens and dots replaced by underscores. The ``args_schema``
    is derived from the MCP ``inputSchema`` JSON Schema using
    ``pydantic.create_model``. Unknown property types fall back to ``str`` to
    tolerate variation in MCP server schema quality.
    """
    server_normalized = normalize_name(server_name)
    tools: list[BaseTool] = []
    for schema in schemas:
        tool_normalized = normalize_name(schema.name)
        full_name = f"mcp_{server_normalized}_{tool_normalized}"
        args_model = _build_args_model(
            tool_name=full_name,
            input_schema=schema.input_schema,
        )
        handler = _build_handler(client, schema.name)
        tools.append(
            StructuredTool.from_function(
                coroutine=handler,
                name=full_name,
                description=schema.description,
                args_schema=args_model,
            )
        )
    return tuple(tools)
