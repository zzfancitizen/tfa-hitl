from __future__ import annotations

import json
import logging
import re

from app.common.types import AgentStatus
from app.supervisor.utils.envelope import _extract_content_strings

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```")
_BARE_JSON_RE = re.compile(r"\{[^{}]*\"status\"\s*:\s*\"[^\"]+\"[^{}]*\}")

_FRIENDLY_TOOL_NAMES: dict[str, str] = {
    "prepare_dispatch_plan": "Preparing dispatch plan",
    "load_skill_body": "Loading skill instructions",
    "load_skill_reference": "Loading reference data",
    "continue_dispatch": "Continuing with specialist",
    "run_python_sandbox": "Running calculation",
    "mcp_TreaFinMCP_V2_list_Financial_Transaction": "Fetching proposal data",
    "fetch_instrument_details": "Fetching instrument details",
    "update_case_context": "Updating case context",
}

_JSON_FRAGMENT_RE = re.compile(r"\{[^{}]*\}")

_SPECIALIST_STATUS_MAP: dict[str, AgentStatus] = {
    "awaiting_input": AgentStatus.awaiting_input,
    "await_confirm": AgentStatus.await_confirm,
    "error": AgentStatus.error,
    "success": AgentStatus.completed,
    "followup": AgentStatus.completed,
}


def extract_message_from_json_response(text: str) -> str:
    for match in _JSON_BLOCK_RE.finditer(text):
        try:
            obj = json.loads(match.group(1).strip())
            if isinstance(obj, dict) and obj.get("message"):
                return str(obj["message"])
        except (json.JSONDecodeError, TypeError):
            continue
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and obj.get("message"):
            return str(obj["message"])
    except (json.JSONDecodeError, TypeError):
        pass
    return text


def humanize_tool_name(raw_name: str) -> str:
    if raw_name in _FRIENDLY_TOOL_NAMES:
        return _FRIENDLY_TOOL_NAMES[raw_name]
    return raw_name.replace("_", " ").capitalize()


def humanize_tool_result(tool_name: str, output: str) -> str:
    friendly = humanize_tool_name(tool_name)
    if not output:
        return f"Completed {friendly}"
    cleaned = _JSON_FRAGMENT_RE.sub("", output).strip()
    if not cleaned or len(cleaned) < len(output) * 0.3:
        return f"Received results from {friendly}"
    if len(cleaned) > 150:
        cleaned = cleaned[:147] + "..."
    return cleaned


def try_parse_status(raw: str, _depth: int = 0) -> AgentStatus | None:
    if _depth > 3:
        return None
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if isinstance(obj, dict):
        if "status" in obj:
            return _SPECIALIST_STATUS_MAP.get(obj["status"])
        preview_raw = obj.get("preview")
        if isinstance(preview_raw, str):
            try:
                preview_obj = json.loads(preview_raw)
            except (json.JSONDecodeError, TypeError):
                preview_obj = None
            if isinstance(preview_obj, dict) and "status" in preview_obj:
                return _SPECIALIST_STATUS_MAP.get(preview_obj["status"])
        for val in obj.values():
            if isinstance(val, str):
                nested = extract_status_from_text(val, _depth=_depth + 1)
                if nested is not None:
                    return nested
    return None


def extract_status_from_text(text: str, _depth: int = 0) -> AgentStatus | None:
    result = try_parse_status(text, _depth=_depth)
    if result is not None:
        return result
    for match in _JSON_BLOCK_RE.finditer(text):
        result = try_parse_status(match.group(1).strip(), _depth=_depth)
        if result is not None:
            logger.warning(
                "status.extraction.fallback",
                extra={"method": "json_block"},
            )
            return result
    for match in _BARE_JSON_RE.finditer(text):
        result = try_parse_status(match.group(0), _depth=_depth)
        if result is not None:
            logger.warning(
                "status.extraction.fallback",
                extra={"method": "bare_json"},
            )
            return result
    return None


def extract_agent_status(messages: list[object]) -> AgentStatus:
    for msg in reversed(messages):
        content = getattr(msg, "content", "")
        for text in _extract_content_strings(content):
            result = extract_status_from_text(text)
            if result is not None:
                return result
    return AgentStatus.completed
