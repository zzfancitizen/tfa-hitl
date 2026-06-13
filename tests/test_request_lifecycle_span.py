from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_stream(*events: dict):
    async def _gen():
        for event in events:
            yield event

    return _gen()


class RequestLifecycleSpanTests(unittest.IsolatedAsyncioTestCase):
    """G7: agent_executor must wrap request_lifecycle with operation=None."""

    async def test_request_lifecycle_passes_operation_none(self) -> None:
        from a2a.types import TaskState  # noqa: F401

        complete_event = {"status": "completed", "content": "ok"}

        captured_kwargs: dict[str, object] = {}

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def fake_track_operation(name: str, **kwargs: object):
            captured_kwargs["name"] = name
            captured_kwargs.update(kwargs)
            yield MagicMock()

        with (
            patch("app.agent_executor.SupervisorAgent") as MockAgent,
            patch(
                "app.core.observability.track_operation",
                side_effect=fake_track_operation,
            ),
        ):
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(complete_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            task = MagicMock()
            task.id = "t-1"
            task.context_id = "c-1"
            ctx = MagicMock()
            ctx.get_user_input.return_value = "hi"
            ctx.current_task = task
            ctx.message = MagicMock()
            ctx.call_context = None

            eq = MagicMock()
            eq.enqueue_event = AsyncMock()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()
                await executor.execute(ctx, eq)

        self.assertEqual(captured_kwargs.get("name"), "request_lifecycle")
        self.assertIn("operation", captured_kwargs)
        self.assertIsNone(captured_kwargs["operation"])


if __name__ == "__main__":
    unittest.main()
