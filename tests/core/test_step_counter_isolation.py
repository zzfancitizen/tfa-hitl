"""Concurrency isolation tests for the per-request StepCounter.

Guards against C1 from the post-merge code review of `7ac755b`:

- C1: ``_step_counter`` was a process-global singleton guarded by a
  ``threading.Lock``. Under concurrent A2A requests (uvicorn interleaves
  async coroutines on a single loop), request B's ``reset_step_counter()``
  would zero request A's accumulated steps mid-flight, and A's
  ``report_step_count(claims=ctx.claims, origin=ctx.origin)`` could emit
  B's residual steps tagged with A's per-request ``MeteringContext``.
  Result: lost billing events, cross-tenant metric attribution.

The fix wraps ``StepCounter`` in a ``ContextVar``, mirroring the existing
``_metering_context`` pattern in the same module. This test asserts that
two concurrent asyncio tasks each see their own counter instance, and
that ``asyncio.create_task`` propagates the parent's counter (so
sub-agent dispatches still aggregate into the parent request's total).
"""

from __future__ import annotations

import asyncio
import unittest

from app.core.metering import (
    _reset_module_state_for_tests,
    get_step_counter,
    reset_step_counter,
)


class StepCounterPerRequestIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        _reset_module_state_for_tests()

    async def asyncTearDown(self) -> None:
        _reset_module_state_for_tests()

    async def test_two_concurrent_requests_see_independent_counters(self) -> None:
        """Each ``asyncio.run``-style request must observe its own counter.

        Simulates two A2A requests racing on the event loop. Each
        ``_request_lifecycle`` coroutine resets the counter at entry,
        records its own tool calls, then reads the total back. With the
        pre-fix process-global singleton, request B's reset zeroes A's
        counter mid-flight and the totals fuse; with ContextVar isolation
        each request sees only its own count.
        """

        async def _request_lifecycle(my_calls: int, hold_ms: int) -> int:
            reset_step_counter()
            counter = get_step_counter()
            for i in range(my_calls):
                counter.record_tool_call(
                    tool_name=f"tool_{i}",
                    description=f"call {i}",
                )
                # Yield so the other request can interleave between
                # individual record_tool_call calls.
                await asyncio.sleep(hold_ms / 1000.0)
            # Read back the total via the same accessor used by
            # ``report_step_count``.
            final_counter = get_step_counter()
            return final_counter.get_total_steps()

        # Run two requests concurrently. Request A records 5 tool calls;
        # B records 2. Both yield between each call so they interleave.
        a_total, b_total = await asyncio.gather(
            _request_lifecycle(my_calls=5, hold_ms=1),
            _request_lifecycle(my_calls=2, hold_ms=1),
        )

        self.assertEqual(
            a_total,
            5,
            f"Request A saw {a_total}; expected its own 5 tool calls. "
            "StepCounter is leaking across concurrent requests.",
        )
        self.assertEqual(
            b_total,
            2,
            f"Request B saw {b_total}; expected its own 2 tool calls. "
            "StepCounter is leaking across concurrent requests.",
        )

    async def test_create_task_inherits_parent_counter(self) -> None:
        """``asyncio.create_task`` must copy the ContextVar, so a
        sub-agent dispatched via ``create_task`` records into the
        parent request's counter — preserving the docstring's stated
        goal of "sub-agents share parent's instance" without the
        cross-request leak.
        """
        reset_step_counter()
        parent_counter = get_step_counter()
        parent_counter.record_tool_call(tool_name="parent_tool", description="parent")

        async def _sub_agent_task() -> int:
            child_counter = get_step_counter()
            child_counter.record_tool_call(tool_name="child_tool", description="child")
            return id(child_counter)

        sub_id = await asyncio.create_task(_sub_agent_task())

        self.assertEqual(
            id(parent_counter),
            sub_id,
            "asyncio.create_task did not propagate the parent's "
            "StepCounter via ContextVar. Sub-agent dispatch will not "
            "aggregate into the parent's request total.",
        )
        # Both records aggregate into the parent counter.
        self.assertEqual(parent_counter.get_total_steps(), 2)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
