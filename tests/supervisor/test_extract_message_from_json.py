from __future__ import annotations


from app.supervisor.agent import _extract_message_from_json_response


class TestExtractMessageFromJsonResponse:
    def test_extracts_message_from_json_code_block(self) -> None:
        raw = '```json\n{"status": "awaiting_input", "message": "Please provide code"}\n```'
        result = _extract_message_from_json_response(raw)
        assert result == "Please provide code"

    def test_extracts_message_from_bare_json(self) -> None:
        raw = '{"status": "awaiting_input", "message": "Please provide code"}'
        result = _extract_message_from_json_response(raw)
        assert result == "Please provide code"

    def test_returns_original_for_plain_text(self) -> None:
        raw = "I understand your request. Let me help you with that."
        result = _extract_message_from_json_response(raw)
        assert result == raw

    def test_returns_original_for_json_without_message(self) -> None:
        raw = '{"status": "completed", "data": "something"}'
        result = _extract_message_from_json_response(raw)
        assert result == raw

    def test_extracts_from_json_block_with_surrounding_text(self) -> None:
        raw = 'Here is the response:\n```json\n{"status": "awaiting_input", "message": "Need company code"}\n```\nPlease respond.'
        result = _extract_message_from_json_response(raw)
        assert "Need company code" in result

    def test_empty_message_returns_original(self) -> None:
        raw = '{"status": "awaiting_input", "message": ""}'
        result = _extract_message_from_json_response(raw)
        assert result == raw
