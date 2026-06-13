from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict


class McpToolSchema(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    description: str
    input_schema: dict[str, object]


def format_for_prompt(
    schemas: tuple[McpToolSchema, ...],
) -> str:
    lines: list[str] = []
    for schema in schemas:
        params = schema.input_schema.get("properties", {})
        param_names = (
            ", ".join(sorted(params.keys())) if isinstance(params, dict) else ""
        )
        lines.append(f"- {schema.name}: {schema.description}")
        if param_names:
            lines.append(f"  Parameters: {param_names}")
        lines.append(
            f"  Schema: {json.dumps(schema.input_schema, separators=(',', ':'))}"
        )
    return "\n".join(lines)
