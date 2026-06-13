from __future__ import annotations

import unittest
from contextvars import ContextVar

from app.agent_executor import AgentExecutor
from app.core.token_usage import (
    LlmTokenUsage,
    record_global_usage,
    reset_global_usage,
)


class _StubSupervisor:
    """Stand-in for SupervisorAgent used only by _log_run_summary.

    Mirrors the post-K1 (cross-Task-safe) supervisor shape: tool-call
    accounting lives in a ``ContextVar`` named ``_tool_call_count_var``,
    NOT a plain instance attribute. Tests that bypass __init__ must
    install the ContextVar themselves — see review H2/L12.
    """

    def __init__(self, *, tool_call_count: int = 0) -> None:
        self._tool_call_count_var: ContextVar[int] = ContextVar(
            "stub_supervisor_tool_call_count", default=0
        )
        self._tool_call_count_var.set(tool_call_count)
        self._last_run_usage = None


class TestRunSummaryReadsGlobalUsage(unittest.TestCase):
    """The run summary must reflect token usage actually recorded during the
    run, not a stale `_last_run_usage` snapshot.

    The supervisor's stream() generator captures `_last_run_usage` in its
    `finally` block, which only runs on aclose. When the executor breaks
    out of the stream loop and immediately logs the summary, the `finally`
    may not have run yet — leaving `_last_run_usage` empty even though
    `_global_usage` has the real numbers. Read from the global accumulator
    directly to avoid the race.
    """

    def setUp(self) -> None:
        reset_global_usage()

    def tearDown(self) -> None:
        reset_global_usage()

    def _make_executor(self, *, tool_call_count: int = 0) -> AgentExecutor:
        executor = AgentExecutor.__new__(AgentExecutor)
        executor._agent = _StubSupervisor(tool_call_count=tool_call_count)  # type: ignore[attr-defined]
        return executor

    def test_summary_uses_global_usage_when_last_run_usage_empty(self) -> None:
        record_global_usage(
            LlmTokenUsage(
                model_name="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
                prompt_tokens=1000,
                completion_tokens=200,
                total_tokens=1200,
                cost_usd=0.05,
            )
        )
        record_global_usage(
            LlmTokenUsage(
                model_name="sap/anthropic--claude-4.6-opus",
                agent_name="proposal",
                prompt_tokens=500,
                completion_tokens=100,
                total_tokens=600,
                cost_usd=0.02,
            )
        )
        executor = self._make_executor(tool_call_count=3)
        with self.assertLogs("app.agent_executor", level="INFO") as cm:
            executor._log_run_summary(
                context_id="ctx-1",
                task_id="task-1",
                status="completed",
                start_time=0.0,
            )
        summary_records = [
            r for r in cm.records if r.getMessage() == "agent.run.summary"
        ]
        self.assertEqual(len(summary_records), 1)
        record = summary_records[0]
        self.assertEqual(getattr(record, "total_llm_call_count"), 2)
        self.assertEqual(getattr(record, "total_prompt_tokens"), 1500)
        self.assertEqual(getattr(record, "total_completion_tokens"), 300)
        self.assertEqual(getattr(record, "total_tokens"), 1800)
        # Review L12: tool_call_count was previously not asserted, hiding
        # K1 fixture leaks. Assert it now reflects the supervisor's
        # ContextVar value, NOT a silent fallback to 0.
        self.assertEqual(getattr(record, "total_tool_call_count"), 3)


class TestRunSummaryRequiresContextVar(unittest.TestCase):
    """Review H2: ``_log_run_summary`` must NOT silently fall back to a
    legacy ``_tool_call_count`` instance attribute when the supervisor lacks
    the post-K1 ``_tool_call_count_var`` ContextVar.

    Before H2, the executor read ``_tool_call_count_var.get()`` first and
    fell back to ``getattr(supervisor, "_tool_call_count", None)``, which
    masked test-fixture leaks where __init__ was bypassed and the new
    ContextVar was never installed. After H2, a malformed supervisor (one
    without ``_tool_call_count_var``) must surface the bug — typically as
    an ``AttributeError`` propagated out of ``_log_run_summary``.
    """

    class _LegacyOnlyStub:
        """Fixture missing the ContextVar — only the deleted legacy attr."""

        def __init__(self) -> None:
            self._tool_call_count = 5  # the deleted shape; should NOT be honored
            self._last_run_usage = None

    def setUp(self) -> None:
        reset_global_usage()

    def tearDown(self) -> None:
        reset_global_usage()

    def test_missing_contextvar_does_not_silently_fall_back_to_legacy_attr(
        self,
    ) -> None:
        executor = AgentExecutor.__new__(AgentExecutor)
        executor._agent = self._LegacyOnlyStub()  # type: ignore[attr-defined]
        with self.assertRaises(AttributeError):
            executor._log_run_summary(
                context_id="ctx-bad",
                task_id="task-bad",
                status="completed",
                start_time=0.0,
            )


if __name__ == "__main__":
    unittest.main()
