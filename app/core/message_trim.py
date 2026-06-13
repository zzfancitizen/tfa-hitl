from __future__ import annotations

import logging
import os
from typing import Protocol, Sequence

from langchain.agents.factory import AgentMiddleware
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    SystemMessage,
    ToolMessage,
    trim_messages,
)

logger = logging.getLogger(__name__)

_DEFAULT_MAX_TOKENS: int = 200_000


class _ModelCallRequest(Protocol):
    messages: list[BaseMessage]
    system_message: object | None

    def override(self, *, messages: list[BaseMessage]) -> _ModelCallRequest: ...


def _resolve_max_tokens(max_tokens: int | None) -> int:
    if max_tokens is not None:
        return max_tokens
    env_value = os.environ.get("LLM_CONTEXT_MAX_TOKENS")
    if env_value is not None:
        try:
            return int(env_value)
        except ValueError:
            logger.warning(
                "message_trim.max_tokens_env_invalid",
                extra={"env_value": env_value},
            )
    return _DEFAULT_MAX_TOKENS


def repair_tool_pairs(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """Remove orphaned AIMessage(tool_calls) groups that lack matching ToolMessages.

    When trim_messages drops ToolMessages but keeps the preceding AIMessage
    with tool_calls, the Anthropic API rejects the sequence. This function
    scans the message list and removes any AIMessage whose tool_call_ids
    are not all answered by immediately following ToolMessages.
    """
    removal_indices: set[int] = set()
    msg_list = list(messages)
    i = 0
    while i < len(msg_list):
        msg = msg_list[i]
        if isinstance(msg, AIMessage) and msg.tool_calls:
            required_ids = {tc["id"] for tc in msg.tool_calls}
            found_ids: set[str] = set()
            group_indices: list[int] = []
            j = i + 1
            while j < len(msg_list) and isinstance(msg_list[j], ToolMessage):
                tool_msg = msg_list[j]
                if tool_msg.tool_call_id in required_ids:
                    found_ids.add(tool_msg.tool_call_id)
                    group_indices.append(j)
                j += 1
            if required_ids != found_ids:
                logger.warning(
                    "repair_tool_pairs.removed_orphan",
                    extra={
                        "missing_ids": sorted(required_ids - found_ids),
                        "ai_message_index": i,
                    },
                )
                removal_indices.add(i)
                removal_indices.update(group_indices)
        i += 1
    return [msg for idx, msg in enumerate(msg_list) if idx not in removal_indices]


def trim_for_llm(
    messages: Sequence[BaseMessage],
    *,
    max_tokens: int | None = None,
) -> list[BaseMessage]:
    if not messages:
        return []
    resolved = _resolve_max_tokens(max_tokens)
    trimmed = trim_messages(
        list(messages),
        max_tokens=resolved,
        token_counter="approximate",
        strategy="last",
        include_system=True,
        start_on="human",
        allow_partial=False,
    )
    return repair_tool_pairs(trimmed)


def _last_tool_round(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """Return the trailing AIMessage(tool_calls)+ToolMessage(s) round if present.

    Used when trim_messages drops everything because a single ToolMessage
    exceeds max_tokens. Forwarding an empty messages array would cause
    SAP AI Core to reject with `'messages' must not be empty`. Keep the
    final tool round verbatim so the upstream provider can decide how
    to handle the oversize.
    """
    msg_list = list(messages)
    last_ai_idx: int | None = None
    for i in range(len(msg_list) - 1, -1, -1):
        msg = msg_list[i]
        if isinstance(msg, AIMessage) and msg.tool_calls:
            last_ai_idx = i
            break
    if last_ai_idx is None:
        return msg_list[-1:] if msg_list else []
    return msg_list[last_ai_idx:]


class MessageTrimMiddleware(AgentMiddleware):
    """AgentMiddleware that trims messages before each LLM call."""

    def __init__(self, *, max_tokens: int | None = None) -> None:
        self._max_tokens = _resolve_max_tokens(max_tokens)

    async def awrap_model_call(
        self,
        request: _ModelCallRequest,
        handler: object,
    ) -> object:
        messages = request.messages
        system_msg = request.system_message

        all_messages: list[BaseMessage] = []
        if system_msg is not None:
            all_messages.append(system_msg)
        all_messages.extend(messages)

        trimmed = trim_for_llm(all_messages, max_tokens=self._max_tokens)

        trimmed_messages: list[BaseMessage] = []
        for msg in trimmed:
            if not isinstance(msg, SystemMessage):
                trimmed_messages.append(msg)

        if not trimmed_messages and messages:
            trimmed_messages = _last_tool_round(messages)
            logger.warning(
                "message_trim.fallback_kept_oversized_tool_round",
                extra={
                    "kept_count": len(trimmed_messages),
                    "max_tokens": self._max_tokens,
                },
            )

        if len(trimmed_messages) == len(messages):
            return await handler(request)  # type: ignore[operator] -- handler is untyped callable

        overridden = request.override(messages=trimmed_messages)
        return await handler(overridden)  # type: ignore[operator] -- handler is untyped callable
