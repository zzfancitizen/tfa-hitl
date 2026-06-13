"""Phase B — H17 regression.

The sandbox uses two layers of pattern blocking:
1. yaml `sandbox_denylist` substring scan in `Enforcer.check_sandbox_code`
2. `_DUNDER_DENYLIST` substring scan in `_run_exec` against the source code

Both are substring-based; both are bypassable by string concatenation
(``"__sub" + "classes__"``). Currently no known RCE exists because
`getattr(` is also in the yaml denylist, but the depth-of-defence is
brittle: a single yaml regression would re-open class-tree traversal.

This phase adds two safety nets:
- Drop ``object`` from ``_SAFE_BUILTINS`` so `object.__dict__` /
  `object.__init_subclass__.__self__` are no longer reachable.
- Replace the dunder substring scan with an AST visitor that inspects
  `ast.Attribute.attr` and string-`ast.Constant` literals so that
  ``getattr(x, "__sub" + "classes__")`` would be caught even if the
  yaml denylist regresses.

Tests pin the public surface that future contributors must preserve.
"""

from __future__ import annotations

import json
import unittest
from unittest import IsolatedAsyncioTestCase

from app.common.tools import create_python_sandbox_tool
from app.common.tools.python_sandbox_tool import _DUNDER_DENYLIST, _SAFE_BUILTINS
from app.guardrails.enforcer import Enforcer


def _make_sandbox_tool():
    return create_python_sandbox_tool(enforcer=Enforcer.from_yaml())


class SandboxBuiltinsHardeningTests(unittest.TestCase):
    """The exposed `_SAFE_BUILTINS` must not contain reflection primitives."""

    def test_object_not_in_safe_builtins(self) -> None:
        self.assertNotIn(
            "object",
            _SAFE_BUILTINS,
            "object grants access to __dict__/__init_subclass__ → "
            "future-proof escape vector. Must remain absent.",
        )

    def test_getattr_not_in_safe_builtins(self) -> None:
        self.assertNotIn("getattr", _SAFE_BUILTINS)

    def test_vars_not_in_safe_builtins(self) -> None:
        self.assertNotIn("vars", _SAFE_BUILTINS)

    def test_setattr_not_in_safe_builtins(self) -> None:
        self.assertNotIn("setattr", _SAFE_BUILTINS)

    def test_globals_not_in_safe_builtins(self) -> None:
        self.assertNotIn("globals", _SAFE_BUILTINS)

    def test_locals_not_in_safe_builtins(self) -> None:
        self.assertNotIn("locals", _SAFE_BUILTINS)

    def test_compile_not_in_safe_builtins(self) -> None:
        self.assertNotIn("compile", _SAFE_BUILTINS)

    def test_eval_not_in_safe_builtins(self) -> None:
        self.assertNotIn("eval", _SAFE_BUILTINS)

    def test_exec_not_in_safe_builtins(self) -> None:
        self.assertNotIn("exec", _SAFE_BUILTINS)

    def test_type_not_in_safe_builtins(self) -> None:
        self.assertNotIn("type", _SAFE_BUILTINS)


class SandboxAstDunderCheckTests(IsolatedAsyncioTestCase):
    """Dunder access must be blocked via AST inspection (Attribute + Constant),
    not just substring scan.
    """

    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_attribute_access_to_dunder_blocked(self) -> None:
        # Direct attribute access surfaces in ast.Attribute.attr
        result = await self.tool.ainvoke({"code": "r = (1).__class__"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("__class__", data["stderr"])

    async def test_string_constant_with_dunder_blocked(self) -> None:
        # Even with literal strings, the AST visitor sees the Constant.
        # (Note: yaml denylist already blocks getattr(, so this would also
        # fail at the enforcer step. The AST check is the inner layer.)
        # Use a code path that doesn't trigger the yaml denylist:
        # assigning a literal string named like a dunder must be rejected.
        code = 'name = "__subclasses__"\nprint(name)'
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("__subclasses__", data["stderr"])

    async def test_safe_code_still_executes(self) -> None:
        # Make sure the AST visitor doesn't break ordinary code.
        result = await self.tool.ainvoke(
            {
                "code": "from decimal import Decimal\nprint(Decimal('1.23') + Decimal('0.01'))"
            }
        )
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("1.24", data["stdout"])

    async def test_safe_dunder_method_call_unaffected(self) -> None:
        # Calling a regular non-denylisted dunder via implicit syntax (e.g.
        # arithmetic) must continue to work — we only block the listed names.
        result = await self.tool.ainvoke({"code": "print(len([1, 2, 3]))"})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("3", data["stdout"])


class SandboxObjectRemovalRuntimeTests(IsolatedAsyncioTestCase):
    """After dropping ``object`` from _SAFE_BUILTINS, runtime references must NameError."""

    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_object_reference_raises_nameerror(self) -> None:
        result = await self.tool.ainvoke({"code": "r = object"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("object", data["stderr"])


class SandboxDunderDenylistFrozensetUnchanged(unittest.TestCase):
    """Sanity: the canonical dunder list must include the well-known reflection names."""

    def test_critical_dunder_names_in_denylist(self) -> None:
        for name in (
            "__class__",
            "__subclasses__",
            "__mro__",
            "__globals__",
            "__builtins__",
            "__code__",
        ):
            self.assertIn(name, _DUNDER_DENYLIST)
