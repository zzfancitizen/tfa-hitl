from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.core.message_trim import (
    MessageTrimMiddleware,
    trim_for_llm,
)


def _make_messages(*, system: bool = True, pairs: int = 1) -> list:
    msgs: list = []
    if system:
        msgs.append(SystemMessage(content="You are a helpful assistant."))
    for i in range(pairs):
        msgs.append(HumanMessage(content=f"Question {i}"))
        msgs.append(AIMessage(content=f"Answer {i}"))
    return msgs


class TestTrimForLlmUnderLimit:
    def test_returns_all_messages_when_under_limit(self) -> None:
        messages = _make_messages(pairs=2)

        result = trim_for_llm(messages, max_tokens=180_000)

        assert len(result) == len(messages)

    def test_preserves_message_order(self) -> None:
        messages = _make_messages(pairs=3)

        result = trim_for_llm(messages, max_tokens=180_000)

        assert [type(m).__name__ for m in result] == [
            type(m).__name__ for m in messages
        ]


class TestTrimForLlmOverLimit:
    def test_drops_oldest_non_system_messages(self) -> None:
        messages = _make_messages(pairs=5)

        result = trim_for_llm(messages, max_tokens=50)

        assert len(result) < len(messages)

    def test_preserves_system_message(self) -> None:
        messages = _make_messages(system=True, pairs=5)

        result = trim_for_llm(messages, max_tokens=50)

        system_msgs = [m for m in result if isinstance(m, SystemMessage)]
        assert len(system_msgs) == 1
        assert system_msgs[0].content == "You are a helpful assistant."

    def test_keeps_most_recent_messages(self) -> None:
        messages = _make_messages(pairs=5)
        last_human = messages[-2]
        last_ai = messages[-1]

        result = trim_for_llm(messages, max_tokens=50)

        assert result[-1].content == last_ai.content
        assert result[-2].content == last_human.content


class TestTrimForLlmNoSystemMessage:
    def test_works_without_system_message(self) -> None:
        messages = _make_messages(system=False, pairs=3)

        result = trim_for_llm(messages, max_tokens=180_000)

        assert len(result) == len(messages)
        assert not any(isinstance(m, SystemMessage) for m in result)

    def test_trims_without_system_message(self) -> None:
        messages = _make_messages(system=False, pairs=5)

        result = trim_for_llm(messages, max_tokens=50)

        assert len(result) < len(messages)


class TestTrimForLlmStartsOnHuman:
    def test_trimmed_result_starts_on_human_or_system(self) -> None:
        messages = _make_messages(system=True, pairs=5)

        result = trim_for_llm(messages, max_tokens=50)

        non_system = [m for m in result if not isinstance(m, SystemMessage)]
        if non_system:
            assert isinstance(non_system[0], HumanMessage)


class TestTrimForLlmDefaultMaxTokens:
    def test_default_max_tokens_is_200k(self) -> None:
        from app.core.message_trim import _DEFAULT_MAX_TOKENS

        assert _DEFAULT_MAX_TOKENS == 200_000

    def test_uses_default_when_no_max_tokens(self) -> None:
        messages = _make_messages(pairs=2)

        result = trim_for_llm(messages)

        assert len(result) == len(messages)

    def test_reads_env_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("LLM_CONTEXT_MAX_TOKENS", "50")
        messages = _make_messages(pairs=5)

        result = trim_for_llm(messages)

        assert len(result) < len(messages)


class TestTrimForLlmReturnType:
    def test_returns_list(self) -> None:
        messages = _make_messages(pairs=1)

        result = trim_for_llm(messages)

        assert isinstance(result, list)

    def test_returns_base_message_instances(self) -> None:
        messages = _make_messages(pairs=1)

        result = trim_for_llm(messages)

        for msg in result:
            assert hasattr(msg, "content")


class TestTrimForLlmEmptyInput:
    def test_empty_list_returns_empty(self) -> None:
        result = trim_for_llm([])

        assert result == []

    def test_system_only_returns_system(self) -> None:
        messages = [SystemMessage(content="system")]

        result = trim_for_llm(messages, max_tokens=50)

        assert len(result) == 1
        assert isinstance(result[0], SystemMessage)


class TestMessageTrimMiddlewareAwrapModelCall(unittest.IsolatedAsyncioTestCase):
    async def test_trims_messages_before_calling_handler(self) -> None:
        middleware = MessageTrimMiddleware(max_tokens=50)
        long_messages = _make_messages(system=False, pairs=10)
        request = MagicMock()
        request.messages = long_messages
        request.system_message = None

        captured_request: list = []

        async def handler(req: object) -> MagicMock:
            captured_request.append(req)
            return MagicMock()

        await middleware.awrap_model_call(request, handler)

        assert len(captured_request) == 1
        overridden = request.override.call_args
        trimmed = overridden.kwargs.get("messages", overridden[1].get("messages", []))
        assert len(trimmed) < len(long_messages)

    async def test_passes_through_when_under_limit(self) -> None:
        middleware = MessageTrimMiddleware(max_tokens=180_000)
        messages = _make_messages(system=False, pairs=2)
        request = MagicMock()
        request.messages = messages
        request.system_message = None

        handler = AsyncMock()

        await middleware.awrap_model_call(request, handler)

        handler.assert_called_once_with(request)

    async def test_preserves_system_message_from_request(self) -> None:
        middleware = MessageTrimMiddleware(max_tokens=50)
        messages = _make_messages(system=False, pairs=10)
        sys_msg = SystemMessage(content="system prompt")
        request = MagicMock()
        request.messages = messages
        request.system_message = sys_msg

        captured_request: list = []

        async def handler(req: object) -> MagicMock:
            captured_request.append(req)
            return MagicMock()

        await middleware.awrap_model_call(request, handler)

        assert len(captured_request) == 1

    async def test_handler_result_returned(self) -> None:
        middleware = MessageTrimMiddleware()
        request = MagicMock()
        request.messages = _make_messages(system=False, pairs=1)
        request.system_message = None
        expected = MagicMock()

        async def handler(req: object) -> MagicMock:
            return expected

        result = await middleware.awrap_model_call(request, handler)

        assert result == expected


class TestMessageTrimMiddlewareOversizedToolRound(unittest.IsolatedAsyncioTestCase):
    """When a single ToolMessage exceeds max_tokens, trim_messages drops everything
    and the middleware would forward an empty messages array, causing SAP AI Core
    to reject the request with `'messages' must not be empty`. The middleware must
    fall back to keeping the last tool round (AIMessage with tool_calls plus its
    matching ToolMessages) verbatim, even though they exceed the budget — the
    upstream provider can then make its own truncation decision.
    """

    async def test_keeps_last_tool_round_when_trim_returns_empty(self) -> None:
        middleware = MessageTrimMiddleware(max_tokens=50)
        huge_payload = "x" * 5_000_000
        ai_with_tool_calls = AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_huge",
                    "name": "list_Financial_Transaction",
                    "args": {"p_keydate": "2026-05-18T00:00:00"},
                }
            ],
        )
        tool_msg = ToolMessage(
            content=huge_payload,
            tool_call_id="call_huge",
            name="list_Financial_Transaction",
        )
        messages: list = [
            HumanMessage(content="Find proposals"),
            ai_with_tool_calls,
            tool_msg,
        ]
        request = MagicMock()
        request.messages = messages
        request.system_message = SystemMessage(content="system prompt")

        async def handler(req: object) -> MagicMock:
            return MagicMock()

        await middleware.awrap_model_call(request, handler)

        forwarded = request.override.call_args.kwargs["messages"]

        assert len(forwarded) > 0, "must not forward empty messages array"
        assert any(
            isinstance(m, ToolMessage) and m.tool_call_id == "call_huge"
            for m in forwarded
        ), "must keep the oversized ToolMessage"
        assert any(isinstance(m, AIMessage) and m.tool_calls for m in forwarded), (
            "must keep the AIMessage that issued the tool call"
        )

    async def test_does_not_truncate_oversized_tool_message_content(self) -> None:
        middleware = MessageTrimMiddleware(max_tokens=50)
        huge_payload = "y" * 3_000_000
        ai_with_tool_calls = AIMessage(
            content="",
            tool_calls=[
                {"id": "call_x", "name": "list_Financial_Transaction", "args": {}}
            ],
        )
        tool_msg = ToolMessage(
            content=huge_payload,
            tool_call_id="call_x",
            name="list_Financial_Transaction",
        )
        request = MagicMock()
        request.messages = [
            HumanMessage(content="Find proposals"),
            ai_with_tool_calls,
            tool_msg,
        ]
        request.system_message = None

        async def handler(req: object) -> MagicMock:
            return MagicMock()

        await middleware.awrap_model_call(request, handler)

        forwarded = request.override.call_args.kwargs["messages"]
        kept_tool_msgs = [m for m in forwarded if isinstance(m, ToolMessage)]
        assert len(kept_tool_msgs) == 1
        assert kept_tool_msgs[0].content == huge_payload, (
            "must NOT truncate; preserving fidelity is the caller's job"
        )
