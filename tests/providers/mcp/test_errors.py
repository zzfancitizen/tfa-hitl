from __future__ import annotations

import pytest

from app.providers.mcp.errors import McpToolError


class TestMcpToolError:
    def test_stores_tool_name_and_detail(self) -> None:
        err = McpToolError(tool_name="list_instruments", detail="connection refused")
        assert err.tool_name == "list_instruments"
        assert err.detail == "connection refused"

    def test_str_includes_tool_name_and_detail(self) -> None:
        err = McpToolError(tool_name="get_metadata", detail="timeout after 30s")
        text = str(err)
        assert "get_metadata" in text
        assert "timeout after 30s" in text

    def test_is_exception(self) -> None:
        err = McpToolError(tool_name="any_tool", detail="some error")
        assert isinstance(err, Exception)
        with pytest.raises(McpToolError):
            raise err
