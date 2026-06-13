from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage


class TestLangchainToOdata:
    def test_human_message_converts_to_human_role(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = HumanMessage(content="Hello")
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "human"
        assert result["content"] == "Hello"

    def test_ai_message_converts_to_ai_role(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = AIMessage(content="Hi there")
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "ai"
        assert result["content"] == "Hi there"

    def test_ai_message_with_tool_calls_includes_tool_calls_json(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        tool_calls = [{"name": "fetch_deals", "args": {"company": "1000"}, "id": "tc1"}]
        msg = AIMessage(content="Let me fetch that", tool_calls=tool_calls)
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "ai"
        parsed = json.loads(result["toolCalls"])
        assert len(parsed) == 1
        assert parsed[0]["name"] == "fetch_deals"
        assert parsed[0]["args"] == {"company": "1000"}
        assert parsed[0]["id"] == "tc1"

    def test_tool_message_converts_to_tool_role_with_tool_name(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = ToolMessage(content="Result data", name="fetch_deals", tool_call_id="tc1")
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "tool"
        assert result["content"] == "Result data"
        assert result["toolName"] == "fetch_deals"

    def test_tool_message_includes_tool_call_id(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = ToolMessage(
            content="Result data", name="fetch_deals", tool_call_id="tc_abc123"
        )
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "tool"
        assert result["content"] == "Result data"
        assert result["toolName"] == "fetch_deals"
        assert "toolCallId" not in result
        tool_calls_parsed = json.loads(result["toolCalls"])
        assert tool_calls_parsed == {"tool_call_id": "tc_abc123"}

    def test_system_message_converts_to_system_role(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = SystemMessage(content="You are a helpful assistant")
        result = langchain_to_odata(msg)[0]

        assert result["role"] == "system"
        assert result["content"] == "You are a helpful assistant"

    def test_list_content_is_json_serialized(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = HumanMessage(content=["part1", "part2"])
        result = langchain_to_odata(msg)[0]

        assert result["content"] == json.dumps(["part1", "part2"])

    def test_empty_string_content_becomes_placeholder(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = HumanMessage(content="")
        result = langchain_to_odata(msg)[0]

        assert result["content"] == "[empty]"

    def test_ai_message_with_only_tool_calls_has_tool_call_placeholder(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        tool_calls = [{"name": "test_tool", "args": {}, "id": "tc1"}]
        msg = AIMessage(content="", tool_calls=tool_calls)
        result = langchain_to_odata(msg)[0]

        assert result["content"] == "[tool call]"
        assert "toolCalls" in result


class TestOdataToLangchain:
    def test_human_role_converts_to_human_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "human", "content": "Hello"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, HumanMessage)
        assert result.content == "Hello"

    def test_user_role_converts_to_human_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "user", "content": "Hello"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, HumanMessage)

    def test_ai_role_converts_to_ai_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "ai", "content": "Hi there"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, AIMessage)
        assert result.content == "Hi there"

    def test_assistant_role_converts_to_ai_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "assistant", "content": "Hi there"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, AIMessage)

    def test_ai_message_with_tool_calls_parses_json(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        tool_calls = [{"name": "fetch_deals", "args": {"company": "1000"}, "id": "tc1"}]
        chat_msg = {
            "role": "ai",
            "content": "Let me fetch",
            "toolCalls": json.dumps(tool_calls),
        }
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, AIMessage)
        assert len(result.tool_calls) == 1
        assert result.tool_calls[0]["name"] == "fetch_deals"
        assert result.tool_calls[0]["args"] == {"company": "1000"}
        assert result.tool_calls[0]["id"] == "tc1"

    def test_ai_message_with_invalid_tool_calls_json_returns_empty_list(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "ai", "content": "Hi", "toolCalls": "invalid-json"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, AIMessage)
        assert result.tool_calls == []

    def test_tool_role_converts_to_tool_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {
            "role": "tool",
            "content": "Result",
            "toolName": "fetch_deals",
            "toolCalls": json.dumps({"tool_call_id": "tc1"}),
        }
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, ToolMessage)
        assert result.content == "Result"
        assert result.name == "fetch_deals"
        assert result.tool_call_id == "tc1"

    def test_system_role_converts_to_system_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "system", "content": "You are helpful"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, SystemMessage)
        assert result.content == "You are helpful"

    def test_tool_message_without_tool_calls_has_recovered_tool_call_id(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "tool", "content": "Result", "toolName": "fetch_deals"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, ToolMessage)
        assert result.content == "Result"
        assert result.name == "fetch_deals"
        assert result.tool_call_id.startswith("recovered_")

    def test_unknown_role_defaults_to_human_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "unknown", "content": "Hello"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, HumanMessage)

    def test_missing_role_defaults_to_human_message(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"content": "Hello"}
        result = odata_to_langchain(chat_msg)

        assert isinstance(result, HumanMessage)

    def test_missing_content_defaults_to_empty_string(self) -> None:
        from app.plugins.agent_memory.message_converter import odata_to_langchain

        chat_msg = {"role": "human"}
        result = odata_to_langchain(chat_msg)

        assert result.content == ""


class TestRoundTrip:
    def test_human_message_round_trip(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        original = HumanMessage(content="Test message")
        odata = langchain_to_odata(original)[0]
        restored = odata_to_langchain(odata)

        assert isinstance(restored, HumanMessage)
        assert restored.content == original.content

    def test_ai_message_with_tool_calls_round_trip(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        tool_calls = [{"name": "test_tool", "args": {"x": 1}, "id": "t1"}]
        original = AIMessage(content="Calling tool", tool_calls=tool_calls)
        odata = langchain_to_odata(original)[0]
        restored = odata_to_langchain(odata)

        assert isinstance(restored, AIMessage)
        assert restored.content == original.content
        assert restored.tool_calls == original.tool_calls

    def test_system_message_round_trip(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        original = SystemMessage(content="System prompt")
        odata = langchain_to_odata(original)[0]
        restored = odata_to_langchain(odata)

        assert isinstance(restored, SystemMessage)
        assert restored.content == original.content

    def test_tool_message_round_trip_preserves_tool_call_id(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        original = ToolMessage(
            content="Tool result", name="fetch_deals", tool_call_id="tc_xyz789"
        )
        odata = langchain_to_odata(original)[0]
        restored = odata_to_langchain(odata)

        assert isinstance(restored, ToolMessage)
        assert restored.content == "Tool result"
        assert restored.name == "fetch_deals"
        assert restored.tool_call_id == "tc_xyz789"


class TestChunking:
    def test_short_content_returns_single_element_list(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = HumanMessage(content="short")
        result = langchain_to_odata(msg)

        assert len(result) == 1
        assert result[0]["content"] == "short"

    def test_long_tool_content_is_truncated_not_chunked(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            _MAX_CONTENT_LENGTH,
            langchain_to_odata,
        )

        content = "x" * 12000
        msg = ToolMessage(content=content, name="big_tool", tool_call_id="tc1")
        result = langchain_to_odata(msg)

        assert len(result) == 1
        assert len(result[0]["content"]) <= _MAX_CONTENT_LENGTH
        assert result[0]["content"].endswith("...[truncated]")
        assert result[0].get("toolCalls") is not None
        assert result[0].get("toolName") == "big_tool"

    def test_long_ai_content_still_splits_into_chunks(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            _MAX_CONTENT_LENGTH,
            langchain_to_odata,
        )

        content = "x" * 12000
        msg = AIMessage(content=content)
        result = langchain_to_odata(msg)

        assert len(result) == 3
        for chunk in result:
            assert len(chunk["content"]) <= _MAX_CONTENT_LENGTH
            assert chunk["content"].startswith("[chunk:")

    def test_merge_reassembles_chunked_messages(self) -> None:
        from app.plugins.agent_memory.message_converter import merge_chunked_odata

        odata_rows = [
            {
                "role": "tool",
                "content": "[chunk:1/3]aaa",
                "toolName": "big_tool",
                "toolCalls": '{"tool_call_id": "tc1"}',
            },
            {"role": "tool", "content": "[chunk:2/3]bbb"},
            {"role": "tool", "content": "[chunk:3/3]ccc"},
        ]
        merged = merge_chunked_odata(odata_rows)

        assert len(merged) == 1
        assert merged[0]["content"] == "aaabbbccc"
        assert merged[0]["toolName"] == "big_tool"
        assert merged[0]["toolCalls"] == '{"tool_call_id": "tc1"}'

    def test_merge_preserves_non_chunked_messages(self) -> None:
        from app.plugins.agent_memory.message_converter import merge_chunked_odata

        odata_rows = [
            {"role": "human", "content": "hello"},
            {"role": "ai", "content": "hi there"},
        ]
        merged = merge_chunked_odata(odata_rows)

        assert len(merged) == 2
        assert merged[0]["content"] == "hello"
        assert merged[1]["content"] == "hi there"

    def test_roundtrip_large_tool_message_preserves_id(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        original_content = "A" * 12000
        msg = ToolMessage(
            content=original_content, name="big_tool", tool_call_id="tc99"
        )

        result = langchain_to_odata(msg)
        assert len(result) == 1

        restored = odata_to_langchain(result[0])
        assert isinstance(restored, ToolMessage)
        assert restored.content.startswith("A" * 100)
        assert restored.content.endswith("...[truncated]")
        assert restored.name == "big_tool"
        assert restored.tool_call_id == "tc99"

    def test_merge_handles_out_of_order_chunks(self) -> None:
        from app.plugins.agent_memory.message_converter import merge_chunked_odata

        odata_rows = [
            {"role": "tool", "content": "[chunk:2/2]second_half"},
            {
                "role": "tool",
                "content": "[chunk:1/2]first_half",
                "toolName": "dispatch",
                "toolCalls": '{"tool_call_id": "tc-abc"}',
            },
        ]
        merged = merge_chunked_odata(odata_rows)

        assert len(merged) == 1
        assert merged[0]["content"] == "first_halfsecond_half"
        assert merged[0]["toolName"] == "dispatch"
        assert merged[0]["toolCalls"] == '{"tool_call_id": "tc-abc"}'

    def test_merge_handles_out_of_order_three_chunks(self) -> None:
        from app.plugins.agent_memory.message_converter import merge_chunked_odata

        odata_rows = [
            {"role": "tool", "content": "[chunk:3/3]ccc"},
            {
                "role": "tool",
                "content": "[chunk:1/3]aaa",
                "toolName": "big_tool",
                "toolCalls": '{"tool_call_id": "tc1"}',
            },
            {"role": "tool", "content": "[chunk:2/3]bbb"},
        ]
        merged = merge_chunked_odata(odata_rows)

        assert len(merged) == 1
        assert merged[0]["content"] == "aaabbbccc"
        assert merged[0]["toolName"] == "big_tool"


class TestToolCallsTruncation:
    def test_large_tool_calls_are_truncated_to_fit_limit(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        large_args = "x" * 6000
        msg = AIMessage(
            content="result",
            tool_calls=[
                {
                    "name": "big_tool",
                    "args": {"data": large_args},
                    "id": "tc-1",
                    "type": "tool_call",
                },
            ],
        )

        chunks = langchain_to_odata(msg)
        for chunk in chunks:
            tc = chunk.get("toolCalls")
            if tc is not None:
                assert len(tc) <= 5000

    def test_truncated_tool_calls_preserve_name_and_id(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        large_args = "y" * 6000
        msg = AIMessage(
            content="result",
            tool_calls=[
                {
                    "name": "my_tool",
                    "args": {"payload": large_args},
                    "id": "tc-42",
                    "type": "tool_call",
                },
                {
                    "name": "other_tool",
                    "args": {"payload": large_args},
                    "id": "tc-43",
                    "type": "tool_call",
                },
            ],
        )

        chunks = langchain_to_odata(msg)
        tc_json = next(c["toolCalls"] for c in chunks if "toolCalls" in c)
        parsed = json.loads(tc_json)

        assert len(parsed) == 2
        assert parsed[0]["name"] == "my_tool"
        assert parsed[0]["id"] == "tc-42"
        assert parsed[1]["name"] == "other_tool"
        assert parsed[1]["id"] == "tc-43"

    def test_short_tool_calls_are_not_truncated(self) -> None:
        from app.plugins.agent_memory.message_converter import langchain_to_odata

        msg = AIMessage(
            content="ok",
            tool_calls=[
                {
                    "name": "small_tool",
                    "args": {"x": 1},
                    "id": "tc-1",
                    "type": "tool_call",
                },
            ],
        )

        chunks = langchain_to_odata(msg)
        tc_json = chunks[0]["toolCalls"]
        parsed = json.loads(tc_json)
        assert parsed[0]["args"] == {"x": 1}

    def test_truncated_tool_calls_round_trip_preserves_identity(self) -> None:
        from app.plugins.agent_memory.message_converter import (
            langchain_to_odata,
            odata_to_langchain,
        )

        large_args = "z" * 6000
        msg = AIMessage(
            content="done",
            tool_calls=[
                {
                    "name": "big_tool",
                    "args": {"data": large_args},
                    "id": "tc-99",
                    "type": "tool_call",
                },
            ],
        )

        chunks = langchain_to_odata(msg)
        restored = odata_to_langchain(chunks[0])

        assert isinstance(restored, AIMessage)
        assert restored.content == "done"
        assert len(restored.tool_calls) == 1
        assert restored.tool_calls[0]["name"] == "big_tool"
        assert restored.tool_calls[0]["id"] == "tc-99"
