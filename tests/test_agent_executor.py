from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent

from a2a.types import TaskState  # noqa: E402
from a2a.utils.errors import ServerError  # noqa: E402


def _make_stream(*events: dict):
    """Return an async generator that yields the given event dicts."""

    async def _gen():
        for event in events:
            yield event

    return _gen()


def _make_slow_stream(*events: dict, delay: float = 0.15):
    """Return an async generator that sleeps *delay* seconds before each event."""

    async def _gen():
        for event in events:
            await asyncio.sleep(delay)
            yield event

    return _gen()


class AgentExecutorTests(unittest.IsolatedAsyncioTestCase):
    """Tests for the A2A AgentExecutor bridge."""

    def _make_context(self, query: str = "test query") -> MagicMock:
        task = MagicMock()
        task.id = "task-1"
        task.context_id = "ctx-1"
        ctx = MagicMock()
        ctx.get_user_input.return_value = query
        ctx.current_task = task
        ctx.message = MagicMock()
        return ctx

    def _make_event_queue(self) -> MagicMock:
        eq = MagicMock()
        eq.enqueue_event = AsyncMock()
        return eq

    async def test_execute_happy_path_emits_working_then_complete(self) -> None:
        working_event = {
            "status": "working",
            "content": "Processing...",
        }
        complete_event = {
            "status": "completed",
            "content": "Done",
        }

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(working_event, complete_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()

                await executor.execute(ctx, eq)

                # First call: immediate heartbeat "Processing your request..."
                # Second call: working event from stream
                working_calls = [
                    c
                    for c in updater.update_status.call_args_list
                    if c[0][0] == TaskState.working
                ]
                self.assertEqual(len(working_calls), 2)

                updater.add_artifact.assert_called_once()
                updater.complete.assert_called_once()
                complete_msg = updater.complete.call_args[0][0]
                self.assertEqual(complete_msg.parts[0].root.text, "Done")

    async def test_execute_input_required_emits_input_required_state(self) -> None:
        input_event = {
            "status": "awaiting_input",
            "content": "Please provide account number",
        }

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(input_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()

                await executor.execute(ctx, eq)

                # First call: immediate heartbeat, last call: input_required
                last_call = updater.update_status.call_args_list[-1]
                self.assertEqual(last_call[0][0], TaskState.input_required)
                self.assertTrue(last_call[1].get("final"))

    async def test_execute_error_status_emits_failed_state(self) -> None:
        error_event = {
            "status": "error",
            "content": "Something went wrong",
        }

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(error_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()

                await executor.execute(ctx, eq)

                # First call: immediate heartbeat, last call: failed
                last_call = updater.update_status.call_args_list[-1]
                self.assertEqual(last_call[0][0], TaskState.failed)
                self.assertTrue(last_call[1].get("final"))

    async def test_execute_stream_exception_raises_server_error(self) -> None:
        async def _failing_stream(q, c):
            raise RuntimeError("LLM unavailable")
            yield  # make it an async generator

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = _failing_stream

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                with self.assertRaises(ServerError):
                    await executor.execute(ctx, eq)

    async def test_execute_cancelled_error_propagates(self) -> None:
        async def _cancelled_stream(q, c):
            raise asyncio.CancelledError()
            yield  # make it an async generator

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = _cancelled_stream

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                with self.assertRaises(asyncio.CancelledError):
                    await executor.execute(ctx, eq)

    async def test_cancel_raises_server_error_with_unsupported_operation(self) -> None:
        from a2a.types import UnsupportedOperationError

        with patch("app.agent_executor.SupervisorAgent"):
            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = MagicMock()

            ctx = self._make_context()
            eq = self._make_event_queue()

            with self.assertRaises(ServerError) as cm:
                await executor.cancel(ctx, eq)

            self.assertIsInstance(cm.exception.error, UnsupportedOperationError)

    async def test_heartbeat_emits_working_during_slow_stream(self) -> None:
        complete_event = {"status": "completed", "content": "Done"}

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_slow_stream(complete_event, delay=0.15)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance
            executor._heartbeat_interval = 0.05

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()

                await executor.execute(ctx, eq)

                heartbeat_calls = [
                    c
                    for c in updater.update_status.call_args_list
                    if c[0][0] == TaskState.working
                    and "." in str(c[0][1])
                    and "<br />" not in str(c[0][1])
                ]
                self.assertGreaterEqual(len(heartbeat_calls), 1)

                updater.add_artifact.assert_called_once()
                updater.complete.assert_called_once()

    async def test_heartbeat_does_not_fire_on_fast_stream(self) -> None:
        complete_event = {"status": "completed", "content": "Done"}

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(complete_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance
            executor._heartbeat_interval = 0.01

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()

                await executor.execute(ctx, eq)

                # Filter for heartbeat-loop calls only (".")
                # Exclude the immediate heartbeat ("Processing your request...")
                heartbeat_loop_calls = [
                    c
                    for c in updater.update_status.call_args_list
                    if c[0][0] == TaskState.working
                    and "." in str(c[0][1])
                    and "<br />" not in str(c[0][1])
                    and "Processing" not in str(c[0][1])
                ]
                self.assertEqual(len(heartbeat_loop_calls), 0)

    async def test_heartbeat_cancelled_on_stream_error(self) -> None:
        async def _slow_error_stream(q, c):
            await asyncio.sleep(0.15)
            raise RuntimeError("LLM unavailable")
            yield  # noqa: unreachable — makes this an async generator

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = _slow_error_stream

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance
            executor._heartbeat_interval = 0.05

            ctx = self._make_context()
            eq = self._make_event_queue()

            tasks_before = asyncio.all_tasks()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                with self.assertRaises(ServerError):
                    await executor.execute(ctx, eq)

            await asyncio.sleep(0.01)
            tasks_after = asyncio.all_tasks()
            new_tasks = tasks_after - tasks_before
            self.assertEqual(len(new_tasks), 0)

    async def test_heartbeat_cancelled_on_cancelled_error(self) -> None:
        async def _slow_cancel_stream(q, c):
            await asyncio.sleep(0.15)
            raise asyncio.CancelledError()
            yield  # noqa: unreachable

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = _slow_cancel_stream

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance
            executor._heartbeat_interval = 0.05

            ctx = self._make_context()
            eq = self._make_event_queue()

            tasks_before = asyncio.all_tasks()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                with self.assertRaises(asyncio.CancelledError):
                    await executor.execute(ctx, eq)

            await asyncio.sleep(0.01)
            tasks_after = asyncio.all_tasks()
            new_tasks = tasks_after - tasks_before
            self.assertEqual(len(new_tasks), 0)

    async def test_heartbeat_no_race_with_rapid_events(self) -> None:
        events = [
            {"status": "working", "content": "Step 1"},
            {"status": "working", "content": "Step 2"},
            {"status": "completed", "content": "Done"},
        ]

        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_slow_stream(*events, delay=0.02)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance
            executor._heartbeat_interval = 0.001

            ctx = self._make_context()
            eq = self._make_event_queue()

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()

                await executor.execute(ctx, eq)

                updater.complete.assert_called_once()
                updater.add_artifact.assert_called_once()

    async def test_default_heartbeat_interval(self) -> None:
        with patch("app.agent_executor.SupervisorAgent"):
            from app.agent_executor import AgentExecutor

            executor = AgentExecutor()
            self.assertEqual(executor._heartbeat_interval, 5.0)

    async def test_custom_heartbeat_interval(self) -> None:
        with patch("app.agent_executor.SupervisorAgent"):
            from app.agent_executor import AgentExecutor

            executor = AgentExecutor(heartbeat_interval=15.0)
            self.assertEqual(executor._heartbeat_interval, 15.0)


class TenantIdExtractionTests(unittest.IsolatedAsyncioTestCase):
    """Tests for IAS tenant id extraction from Authorization header (G1)."""

    def _make_context_with_headers(self, headers: dict[str, str] | None) -> MagicMock:
        task = MagicMock()
        task.id = "task-1"
        task.context_id = "ctx-1"
        ctx = MagicMock()
        ctx.get_user_input.return_value = "q"
        ctx.current_task = task
        ctx.message = MagicMock()
        if headers is None:
            ctx.call_context = None
        else:
            call_ctx = MagicMock()
            call_ctx.state = {"headers": headers}
            ctx.call_context = call_ctx
        return ctx

    def _make_event_queue(self) -> MagicMock:
        eq = MagicMock()
        eq.enqueue_event = AsyncMock()
        return eq

    async def _run_executor(self, ctx: MagicMock) -> None:
        complete_event = {"status": "completed", "content": "ok"}
        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
            instance = MockAgent.return_value
            instance.stream = MagicMock(
                side_effect=lambda q, c: _make_stream(complete_event)
            )

            from app.agent_executor import AgentExecutor

            executor = AgentExecutor.__new__(AgentExecutor)
            executor._agent = instance

            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                updater = MockUpdater.return_value
                updater.update_status = AsyncMock()
                updater.add_artifact = AsyncMock()
                updater.complete = AsyncMock()
                await executor.execute(ctx, self._make_event_queue())

    async def test_execute_calls_set_tenant_id_with_sap_gtid(self) -> None:
        ctx = self._make_context_with_headers({"authorization": "Bearer fake-token"})
        fake_claims = MagicMock()
        fake_claims.sap_gtid = "tenant-abc"
        with (
            patch("app.agent_executor.parse_token", return_value=fake_claims),
            patch("app.agent_executor.set_tenant_id") as mock_set,
        ):
            await self._run_executor(ctx)
            mock_set.assert_called_once_with("tenant-abc")

    async def test_execute_skips_when_no_authorization_header(self) -> None:
        ctx = self._make_context_with_headers({})
        with (
            patch("app.agent_executor.parse_token") as mock_parse,
            patch("app.agent_executor.set_tenant_id") as mock_set,
        ):
            await self._run_executor(ctx)
            mock_parse.assert_not_called()
            mock_set.assert_not_called()

    async def test_execute_skips_when_call_context_missing(self) -> None:
        ctx = self._make_context_with_headers(None)
        with (
            patch("app.agent_executor.parse_token") as mock_parse,
            patch("app.agent_executor.set_tenant_id") as mock_set,
        ):
            await self._run_executor(ctx)
            mock_parse.assert_not_called()
            mock_set.assert_not_called()

    async def test_execute_swallows_ias_token_error(self) -> None:
        from app.agent_executor import IASTokenError

        ctx = self._make_context_with_headers({"authorization": "Bearer bad-token"})
        with (
            patch(
                "app.agent_executor.parse_token",
                side_effect=IASTokenError("malformed"),
            ),
            patch("app.agent_executor.set_tenant_id") as mock_set,
        ):
            await self._run_executor(ctx)
            mock_set.assert_not_called()

    async def test_execute_skips_when_sap_gtid_missing(self) -> None:
        ctx = self._make_context_with_headers({"authorization": "Bearer fake-token"})
        fake_claims = MagicMock()
        fake_claims.sap_gtid = None
        with (
            patch("app.agent_executor.parse_token", return_value=fake_claims),
            patch("app.agent_executor.set_tenant_id") as mock_set,
        ):
            await self._run_executor(ctx)
            mock_set.assert_not_called()


if __name__ == "__main__":
    unittest.main()
