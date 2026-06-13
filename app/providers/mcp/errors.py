from __future__ import annotations


class McpToolError(Exception):
    def __init__(self, *, tool_name: str, detail: str) -> None:
        super().__init__(f"MCP tool '{tool_name}' failed: {detail}")
        self.tool_name = tool_name
        self.detail = detail
