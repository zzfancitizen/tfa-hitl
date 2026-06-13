"""Concurrency isolation tests for SupervisorAgent counters.

Guards against C1/C6 from the MCP migration code review:

- C1: ``_llm_call_count`` / ``_tool_call_count`` were instance fields
  on a process-singleton agent. Two concurrent ``stream()`` invocations
  raced on these counters, so ``max_llm_calls_per_request`` could cut
  off requests at the wrong time and ``agent.finished`` log fields
  were polluted across requests.

- C6: A regression-blocker test that two concurrent stream calls with
  different ``context_id`` values do not see each other's counts.

Behaviour-only assertions — we read counts via ``stream``'s observable
output (the ``agent.finished`` log entry), not via instance attribute.
"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.supervisor.agent import SupervisorAgent


class _AsyncEventStream:
    """Minimal async iterator over a fixed event list."""

    def __init__(self, items: list) -> None:
        self._items = items
        self._idx = 0

    def __aiter__(self) -> "_AsyncEventStream":
        return self

    async def __anext__(self) -> object:
        # Yield to the loop so concurrent streams can interleave.
        await asyncio.sleep(0)
        if self._idx >= len(self._items):
            raise StopAsyncIteration
        item = self._items[self._idx]
        self._idx += 1
        return item


def _build_test_agent() -> SupervisorAgent:
    llm_mock = MagicMock()
    llm_mock.bind_tools.return_value = llm_mock
    loader = MagicMock()
    loader.format_skill_summaries_for_prompt.return_value = ""
    loader.get_all_names.return_value = []
    dispatch = MagicMock()
    with patch(
        "app.supervisor.agent._build_default_dispatch_backend",
        return_value=dispatch,
    ):
        agent = SupervisorAgent(
            llm=llm_mock,
            skill_loader=loader,
            dispatch_backend=dispatch,
        )
    return agent


def _tool_start_event(tool_name: str, run_id: str) -> dict:
    return {
        "event": "on_tool_start",
        "name": tool_name,
        "run_id": run_id,
        "data": {"input": {}},
        "parent_ids": [],
    }


class SupervisorConcurrentStreamIsolationTests(unittest.IsolatedAsyncioTestCase):
    """Counters must be per-request, not shared across concurrent streams."""

    async def test_concurrent_streams_report_their_own_tool_count(self) -> None:
        """Two concurrent streams must each see ITS own tool count.

        Stream A emits 5 tool starts; stream B emits 2. With shared
        instance state the agent.finished log values get fused; with
        per-request counters each context sees its own number.
        """
        agent = _build_test_agent()

        a_events = [
            _tool_start_event("update_case_context", f"a-{i}") for i in range(5)
        ]
        b_events = [
            _tool_start_event("prepare_dispatch_plan", f"b-{i}") for i in range(2)
        ]

        # One mocked graph that demuxes by thread_id (= context_id).
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        graph = MagicMock()
        graph.aget_state = AsyncMock(return_value=mock_state)

        def _astream(_inputs: dict, config: dict, **_kwargs) -> object:
            ctx = config["configurable"]["thread_id"]
            return _AsyncEventStream(a_events if ctx == "ctx-A" else b_events)

        graph.astream_events = MagicMock(side_effect=_astream)
        agent.graph = graph

        finished_counts: dict[str, int] = {}

        from app.supervisor import agent as supervisor_module

        original_info = supervisor_module.logger.info

        def _spy(event: str, *args, **kwargs) -> None:
            if event == "agent.finished":
                extra = kwargs.get("extra", {})
                finished_counts[extra["context_id"]] = extra["tool_call_count"]
            return original_info(event, *args, **kwargs)

        async def _run(ctx: str) -> None:
            async for _ in agent.stream("q", ctx):
                pass

        with patch.object(supervisor_module.logger, "info", side_effect=_spy):
            await asyncio.gather(_run("ctx-A"), _run("ctx-B"))

        self.assertEqual(
            finished_counts.get("ctx-A"),
            5,
            f"ctx-A saw {finished_counts.get('ctx-A')}; expected its own 5 tool starts. "
            "Counter is leaking across concurrent streams.",
        )
        self.assertEqual(
            finished_counts.get("ctx-B"),
            2,
            f"ctx-B saw {finished_counts.get('ctx-B')}; expected its own 2 tool starts. "
            "Counter is leaking across concurrent streams.",
        )


if __name__ == "__main__":
    unittest.main()
