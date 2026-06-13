from __future__ import annotations

from typing import Sequence

from langchain_core.messages import SystemMessage

from app.common.types import CaseContext


def build_cached_system_message(text: str) -> SystemMessage:
    return SystemMessage(
        content=[
            {
                "type": "text",
                "text": text,
                "cache_control": {"type": "ephemeral"},
            }
        ]
    )


def format_case_context_preamble(case_context: CaseContext) -> str:
    fields = {key: value for key, value in case_context.fields.items() if value}
    if not fields:
        return ""
    lines = ["[Case Context]"]
    lines.extend(f"{key}: {value}" for key, value in fields.items())
    return "\n".join(lines)


def format_tool_summaries(tools: Sequence[object]) -> str:
    if not tools:
        return ""
    lines = ["Available tools:"]
    for t in tools:
        name = getattr(t, "name", "unknown")
        description = getattr(t, "description", "")
        lines.append(f"- {name}: {description}")
    return "\n".join(lines)
