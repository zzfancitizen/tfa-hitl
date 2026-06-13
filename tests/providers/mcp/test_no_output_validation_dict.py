"""Phase F — H8 regression.

The MCP SDK populates ``ClientSession._tool_output_schemas`` from the
server-published tool list and uses it to validate every ``call_tool``
response. Some treasury MCP servers emit OData-shaped responses that do
not strictly match the published JSON schema, so we swap in
``_NoOutputValidationDict`` — a dict whose ``__setitem__`` is a no-op —
to silently drop every schema registration. This regression pins the
no-op behaviour so a future contributor can't quietly break the swap.
"""

from __future__ import annotations

import unittest

from app.providers.mcp.client import _NoOutputValidationDict


class NoOutputValidationDictTests(unittest.TestCase):
    def test_setitem_is_noop(self) -> None:
        d: _NoOutputValidationDict = _NoOutputValidationDict()
        d["tool_a"] = {"type": "object", "properties": {}}
        self.assertEqual(len(d), 0)
        self.assertNotIn("tool_a", d)

    def test_multiple_setitems_remain_noop(self) -> None:
        d: _NoOutputValidationDict = _NoOutputValidationDict()
        for i in range(10):
            d[f"tool_{i}"] = i
        self.assertEqual(len(d), 0)

    def test_is_a_dict_instance(self) -> None:
        # The MCP SDK relies on the substituted object being a dict so it
        # can call setitem on it. Subclass must remain a dict.
        d = _NoOutputValidationDict()
        self.assertIsInstance(d, dict)

    def test_get_on_unset_key_returns_default(self) -> None:
        d: _NoOutputValidationDict = _NoOutputValidationDict()
        d["tool_x"] = "anything"
        self.assertIsNone(d.get("tool_x"))
        self.assertEqual(d.get("tool_x", "fallback"), "fallback")
