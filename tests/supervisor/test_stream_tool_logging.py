from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock


class SupervisorStreamToolLoggingTests(unittest.IsolatedAsyncioTestCase):
    """on_tool_start / on_tool_end events must be logged to the backend logger."""

    def _make_agent(self) -> object:
        from app.supervisor.agent import SupervisorAgent
        from app.supervisor.dispatch_contract import NoopDispatchBackend

        mock_llm = MagicMock()
        mock_llm.bind_tools = MagicMock(return_value=mock_llm)
        return SupervisorAgent(
            llm=mock_llm,
            dispatch_backend=NoopDispatchBackend(),
        )

    async def _collect_stream_logs(
        self, fake_events: list[dict[str, object]]
    ) -> list[object]:
        agent = self._make_agent()

        final_msg = MagicMock()
        final_msg.content = "Final response text"
        final_msg.tool_calls = []

        async def fake_astream_events(
            inputs: object, config: object, version: str = "v2"
        ):  # type: ignore[override]
            for evt in fake_events:
                yield evt

        agent.graph.astream_events = fake_astream_events

        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        with self.assertLogs("app.supervisor.agent", level="INFO") as cm:
            events = []
            async for event in agent.stream("test query", "ctx-log-test"):
                events.append(event)
            return cm.records

    async def test_logs_tool_start_event(self) -> None:
        fake_events = [
            {
                "event": "on_tool_start",
                "name": "load_skill_body",
                "run_id": "run-1",
                "data": {},
            },
        ]
        records = await self._collect_stream_logs(fake_events)
        tool_start_records = [r for r in records if r.message == "stream.tool_start"]
        self.assertTrue(len(tool_start_records) > 0)
        self.assertEqual(
            getattr(tool_start_records[0], "used_tool", None), "load_skill_body"
        )

    async def test_logs_tool_end_event(self) -> None:
        fake_events = [
            {
                "event": "on_tool_start",
                "name": "fetch_deals",
                "run_id": "run-2",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": "fetch_deals",
                "run_id": "run-2",
                "data": {"output": "some result data"},
            },
        ]
        records = await self._collect_stream_logs(fake_events)
        tool_end_records = [r for r in records if r.message == "stream.tool_end"]
        self.assertTrue(len(tool_end_records) > 0)
        self.assertEqual(getattr(tool_end_records[0], "used_tool", None), "fetch_deals")

    async def test_deduplicates_tool_start_by_run_id(self) -> None:
        fake_events = [
            {
                "event": "on_tool_start",
                "name": "load_skill_body",
                "run_id": "run-dup",
                "data": {},
            },
            {
                "event": "on_tool_start",
                "name": "load_skill_body",
                "run_id": "run-dup",
                "data": {},
            },
        ]
        records = await self._collect_stream_logs(fake_events)
        tool_start_records = [r for r in records if r.message == "stream.tool_start"]
        self.assertEqual(len(tool_start_records), 1)


if __name__ == "__main__":
    unittest.main()
