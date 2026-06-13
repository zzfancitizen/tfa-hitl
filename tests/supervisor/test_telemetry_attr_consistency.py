"""Regression guards: SupervisorAgent telemetry attribute *form* consistency.

When the MCP refactor migrated ``_llm_call_count`` / ``_tool_call_count`` from
plain instance attributes to ``ContextVar``-backed variables (for cross-Task
safety), main's auto-merged telemetry hooks kept addressing the old names.
These tests lock in the post-merge invariant: there is no
``_llm_call_count`` / ``_tool_call_count`` *attribute*; the source of truth
is exclusively the ``_var`` ContextVar.

Why this is a unit test (not just an integration test):
  Catching an AttributeError at the call site only fires *after* a particular
  telemetry branch is reached at runtime. By asserting the attribute shape
  directly, any future regression that accidentally adds back a plain
  ``self._llm_call_count = ...`` is caught at import / construction time.
"""

from __future__ import annotations

import re
import unittest
from contextvars import ContextVar
from pathlib import Path
from unittest.mock import MagicMock

import pytest


pytestmark = pytest.mark.asyncio(loop_scope="function")


def _build_agent() -> object:
    from app.supervisor.agent import SupervisorAgent
    from app.supervisor.dispatch_contract import NoopDispatchBackend

    mock_llm = MagicMock()
    mock_llm.bind_tools = MagicMock(return_value=mock_llm)
    return SupervisorAgent(
        llm=mock_llm,
        dispatch_backend=NoopDispatchBackend(),
    )


class SupervisorTelemetryAttrShapeTests(unittest.TestCase):
    """Lock the ContextVar-only design of telemetry counters."""

    def test_call_count_vars_are_context_vars(self) -> None:
        agent = _build_agent()
        self.assertIsInstance(agent._llm_call_count_var, ContextVar)
        self.assertIsInstance(agent._tool_call_count_var, ContextVar)

    def test_no_plain_call_count_instance_attributes(self) -> None:
        """Reading either attribute *without* the ``_var`` suffix must fail."""
        agent = _build_agent()
        with self.assertRaises(AttributeError):
            _ = agent._llm_call_count  # type: ignore[attr-defined]
        with self.assertRaises(AttributeError):
            _ = agent._tool_call_count  # type: ignore[attr-defined]

    def test_call_count_vars_default_to_zero(self) -> None:
        agent = _build_agent()
        self.assertEqual(agent._llm_call_count_var.get(), 0)
        self.assertEqual(agent._tool_call_count_var.get(), 0)


class SupervisorAgentSourceShapeTests(unittest.TestCase):
    """Static check on the source file: no ``self._<x>_call_count`` reads/writes
    that lack the ``_var`` suffix. A failing pattern almost always means a
    telemetry hook was re-introduced from main without proper translation.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls._source = (
            Path(__file__).resolve().parents[2] / "app" / "supervisor" / "agent.py"
        ).read_text(encoding="utf-8")

    def _bad_lines(self, source: str) -> list[tuple[int, str]]:
        # Match self._llm_call_count or self._tool_call_count *not* immediately
        # followed by _var. Lookahead avoids matching the legitimate
        # _llm_call_count_var / _tool_call_count_var identifiers.
        bad_re = re.compile(r"self\._(?:llm|tool)_call_count(?!_var)")
        offenders: list[tuple[int, str]] = []
        for idx, line in enumerate(source.splitlines(), start=1):
            if bad_re.search(line):
                offenders.append((idx, line.strip()))
        return offenders

    def test_no_plain_call_count_in_source(self) -> None:
        offenders = self._bad_lines(self._source)
        self.assertEqual(
            offenders,
            [],
            msg=(
                "SupervisorAgent.py contains references to "
                "self._llm_call_count / self._tool_call_count without the "
                "_var ContextVar suffix. These must be translated to "
                "self._<x>_call_count_var.get() / .set(...). Offenders:\n"
                + "\n".join(f"  line {ln}: {ln_text}" for ln, ln_text in offenders)
            ),
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
