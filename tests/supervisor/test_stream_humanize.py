from __future__ import annotations

import pytest

from app.supervisor.agent import _humanize_tool_name, _humanize_tool_result

_MCP_LIST_TOOL = "mcp_TreaFinMCP_V2_list_Financial_Transaction"


class TestHumanizeToolName:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("prepare_dispatch_plan", "Preparing dispatch plan"),
            ("load_skill_body", "Loading skill instructions"),
            ("load_skill_reference", "Loading reference data"),
            ("continue_dispatch", "Continuing with specialist"),
            ("run_python_sandbox", "Running calculation"),
            (_MCP_LIST_TOOL, "Fetching proposal data"),
            ("fetch_instrument_details", "Fetching instrument details"),
        ],
    )
    def test_known_tool_names_map_to_friendly_labels(
        self, raw: str, expected: str
    ) -> None:
        assert _humanize_tool_name(raw) == expected

    def test_unknown_tool_name_uses_fallback(self) -> None:
        result = _humanize_tool_name("some_new_fancy_tool")
        assert result == "Some new fancy tool"

    def test_single_word_tool_name(self) -> None:
        result = _humanize_tool_name("analyze")
        assert result == "Analyze"


class TestHumanizeToolResult:
    def test_short_plain_text_preserved(self) -> None:
        result = _humanize_tool_result(
            _MCP_LIST_TOOL, "Found 5 deals matching criteria"
        )
        assert result == "Found 5 deals matching criteria"

    def test_json_heavy_output_replaced(self) -> None:
        raw = '{"deals": [{"id": 1, "amount": 50000}, {"id": 2, "amount": 75000}]}'
        result = _humanize_tool_result(_MCP_LIST_TOOL, raw)
        assert result == "Received results from Fetching proposal data"

    def test_empty_output_returns_completed_message(self) -> None:
        result = _humanize_tool_result("load_skill_body", "")
        assert result == "Completed Loading skill instructions"

    def test_long_text_truncated(self) -> None:
        long_text = "Some readable result. " * 20
        result = _humanize_tool_result(_MCP_LIST_TOOL, long_text)
        assert len(result) <= 150

    def test_text_with_embedded_json_cleaned(self) -> None:
        raw = 'Found results: {"status": "success", "count": 3} in database'
        result = _humanize_tool_result(_MCP_LIST_TOOL, raw)
        assert "{" not in result
