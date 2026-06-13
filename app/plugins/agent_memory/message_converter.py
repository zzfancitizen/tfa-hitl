from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

_MAX_CONTENT_LENGTH = 5000
_CHUNK_HEADER_BUDGET = 30
_EFFECTIVE_CHUNK_SIZE = _MAX_CONTENT_LENGTH - _CHUNK_HEADER_BUDGET

_CHUNK_PREFIX_RE = re.compile(r"^\[chunk:(\d+)/(\d+)\]")


def langchain_to_odata(msg: BaseMessage) -> list[dict[str, Any]]:
    role = _get_role(msg)
    content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)

    if not content:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            content = "[tool call]"
        else:
            content = "[empty]"

    tool_name: str | None = None
    tool_calls_json: str | None = None

    if isinstance(msg, ToolMessage):
        tool_name = getattr(msg, "name", None)
        if msg.tool_call_id:
            tool_calls_json = json.dumps({"tool_call_id": msg.tool_call_id})
    if isinstance(msg, AIMessage) and msg.tool_calls:
        tool_calls_json = json.dumps(msg.tool_calls)
        if len(tool_calls_json) > _MAX_CONTENT_LENGTH:
            tool_calls_json = _truncate_tool_calls(msg.tool_calls)

    if isinstance(msg, ToolMessage) and len(content) > _MAX_CONTENT_LENGTH:
        content = content[:_EFFECTIVE_CHUNK_SIZE] + "...[truncated]"
        logger.info(
            "message_converter.tool_content_truncated",
            extra={
                "tool_name": tool_name or "",
                "original_length": len(msg.content)
                if isinstance(msg.content, str)
                else 0,
                "truncated_length": len(content),
            },
        )

    if len(content) <= _MAX_CONTENT_LENGTH:
        result: dict[str, Any] = {"role": role, "content": content}
        if tool_name is not None:
            result["toolName"] = tool_name
        if tool_calls_json is not None:
            result["toolCalls"] = tool_calls_json
        return [result]

    total_chunks = (len(content) + _EFFECTIVE_CHUNK_SIZE - 1) // _EFFECTIVE_CHUNK_SIZE
    chunks: list[dict[str, Any]] = []

    for i in range(total_chunks):
        start = i * _EFFECTIVE_CHUNK_SIZE
        end = start + _EFFECTIVE_CHUNK_SIZE
        prefix = f"[chunk:{i + 1}/{total_chunks}]"
        chunk_content = prefix + content[start:end]

        chunk_dict: dict[str, Any] = {"role": role, "content": chunk_content}
        if i == 0:
            if tool_name is not None:
                chunk_dict["toolName"] = tool_name
            if tool_calls_json is not None:
                chunk_dict["toolCalls"] = tool_calls_json

        chunks.append(chunk_dict)

    logger.info(
        "message_converter.content_chunked",
        extra={
            "role": role,
            "original_length": len(content),
            "chunk_count": total_chunks,
        },
    )
    return chunks


def merge_chunked_odata(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    consumed: set[int] = set()

    for i, msg in enumerate(messages):
        if i in consumed:
            continue
        content = msg.get("content", "") or ""
        match = _CHUNK_PREFIX_RE.match(content)
        if not match:
            merged.append(msg)
            continue

        total = int(match.group(2))
        group: list[tuple[int, int, dict[str, Any]]] = []

        for j in range(i, len(messages)):
            if j in consumed:
                continue
            c = messages[j].get("content", "") or ""
            m = _CHUNK_PREFIX_RE.match(c)
            if (
                m
                and int(m.group(2)) == total
                and messages[j].get("role") == msg.get("role")
            ):
                group.append((int(m.group(1)), j, messages[j]))
            elif group:
                break

        if len(group) < total:
            merged.append(msg)
            continue

        group.sort(key=lambda t: t[0])
        for _, idx, _ in group:
            consumed.add(idx)

        first = (
            next(
                entry
                for entry in group
                if entry[2].get("toolName") is not None
                or entry[2].get("toolCalls") is not None
            )
            if any(
                e[2].get("toolName") is not None or e[2].get("toolCalls") is not None
                for e in group
            )
            else group[0]
        )
        parts = [
            _CHUNK_PREFIX_RE.sub("", entry[2].get("content", "") or "")
            for entry in group
        ]

        reassembled: dict[str, Any] = {
            "role": msg.get("role"),
            "content": "".join(parts),
        }
        if first[2].get("toolName") is not None:
            reassembled["toolName"] = first[2]["toolName"]
        if first[2].get("toolCalls") is not None:
            reassembled["toolCalls"] = first[2]["toolCalls"]

        merged.append(reassembled)

    return merged


def odata_to_langchain(chat_msg: dict[str, str | None]) -> BaseMessage:
    role = chat_msg.get("role", "human")
    content = chat_msg.get("content", "") or ""

    if role in ("human", "user"):
        return HumanMessage(content=content)
    elif role in ("ai", "assistant"):
        tool_calls: list[dict[str, object]] = []
        tool_calls_str = chat_msg.get("toolCalls")
        if tool_calls_str:
            try:
                parsed = json.loads(tool_calls_str)
                if isinstance(parsed, list):
                    tool_calls = [_sanitize_tool_call(tc) for tc in parsed]
            except json.JSONDecodeError:
                tool_calls = []
        return AIMessage(content=content, tool_calls=tool_calls)
    elif role == "tool":
        tool_call_id = ""
        tool_calls_str = chat_msg.get("toolCalls")
        if tool_calls_str:
            try:
                parsed = json.loads(tool_calls_str)
                if isinstance(parsed, dict):
                    tool_call_id = parsed.get("tool_call_id", "")
            except json.JSONDecodeError:
                pass
        if not tool_call_id:
            import uuid

            tool_call_id = f"recovered_{uuid.uuid4().hex[:24]}"
        return ToolMessage(
            content=content,
            name=chat_msg.get("toolName") or "",
            tool_call_id=tool_call_id,
        )
    elif role == "system":
        return SystemMessage(content=content)
    return HumanMessage(content=content)


def _get_role(msg: BaseMessage) -> str:
    if isinstance(msg, HumanMessage):
        return "human"
    elif isinstance(msg, AIMessage):
        return "ai"
    elif isinstance(msg, ToolMessage):
        return "tool"
    elif isinstance(msg, SystemMessage):
        return "system"
    return "human"


def _truncate_tool_calls(tool_calls: list[dict[str, object]]) -> str:
    summary = [
        {
            "name": tc.get("name", ""),
            "id": tc.get("id", ""),
            "args": "[truncated]",
            "type": tc.get("type", "tool_call"),
        }
        for tc in tool_calls
    ]
    logger.warning(
        "message_converter.tool_calls_truncated",
        extra={"tool_count": len(tool_calls)},
    )
    return json.dumps(summary)


def _sanitize_tool_call(tc: dict[str, object]) -> dict[str, object]:
    if not isinstance(tc, dict):
        return tc
    args = tc.get("args")
    if not isinstance(args, dict):
        return {**tc, "args": {}}
    return tc
