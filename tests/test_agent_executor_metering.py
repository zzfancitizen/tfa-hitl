from __future__ import annotations

import unittest
from typing import Sequence
from unittest.mock import AsyncMock, MagicMock, patch

from tests.core.metering_helpers import (
    StubClaims as _StubClaims,
    TEST_SYSTEM_ROLE as _TEST_SYSTEM_ROLE,
    attrs_of as _attrs_of,
    data_points_for as _data_points_for,
    new_reader_provider as _new_reader_provider,
    value_of as _value_of,
)


def _make_stream(*events: dict):
    async def _gen():
        for event in events:
            yield event

    return _gen()


def _patch_env() -> dict[str, str]:
    return {
        "APPFND_CLD_SYSTEM_ROLE": _TEST_SYSTEM_ROLE,
        "SAP_METERING_ENTITY_ID": "AI-LPR999-STEP-0101-26Q1",
    }


def _make_context(
    *, query: str = "hello", origin_header: str | None = "JOULE_CLIENT"
) -> MagicMock:
    task = MagicMock()
    task.id = "task-1"
    task.context_id = "ctx-1"
    ctx = MagicMock()
    ctx.get_user_input.return_value = query
    ctx.current_task = task
    ctx.message = MagicMock()
    headers: dict[str, str] = {"authorization": "Bearer fake"}
    if origin_header is not None:
        headers["x-sap-origin"] = origin_header
    call_ctx = MagicMock()
    call_ctx.state = {"headers": headers}
    ctx.call_context = call_ctx
    return ctx


def _make_event_queue() -> MagicMock:
    eq = MagicMock()
    eq.enqueue_event = AsyncMock()
    return eq


class TestAgentExecutorMetering(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    async def _run_executor(
        self,
        *,
        events: Sequence[dict],
        origin_header: str | None = "JOULE_CLIENT",
        claims: _StubClaims | None = None,
    ) -> None:
        with patch.dict("os.environ", _patch_env()):
            with patch("app.agent_executor.parse_token") as parse_mock:
                if claims is not None:
                    parse_mock.return_value = claims
                else:
                    parse_mock.side_effect = Exception("no token")
                with patch("app.agent_executor.set_tenant_id"):
                    with patch("app.agent_executor.SupervisorAgent") as MockAgent:
                        instance = MockAgent.return_value
                        instance.stream = MagicMock(
                            side_effect=lambda q, c: _make_stream(*events)
                        )
                        from app.agent_executor import AgentExecutor

                        executor = AgentExecutor.__new__(AgentExecutor)
                        executor._agent = instance
                        executor._heartbeat_interval = 100.0
                        ctx = _make_context(origin_header=origin_header)
                        eq = _make_event_queue()
                        with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                            updater = MockUpdater.return_value
                            updater.update_status = AsyncMock()
                            updater.add_artifact = AsyncMock()
                            updater.complete = AsyncMock()
                            await executor.execute(ctx, eq)

    async def test_emits_one_ops_count_with_correct_attrs(self) -> None:
        await self._run_executor(
            events=[{"status": "completed", "content": "done"}],
            claims=_StubClaims("tenant-123"),
            origin_header="JOULE_CLIENT",
        )

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)
        attrs = _attrs_of(points[0])
        self.assertEqual(attrs["sap.tenancy.tenant_id"], "tenant-123")
        self.assertEqual(attrs["sap.ai.agent.trigger.type"], "JOULE_CLIENT")

    async def test_zero_step_falls_back_to_one(self) -> None:
        await self._run_executor(
            events=[{"status": "completed", "content": "done"}],
            claims=_StubClaims("tenant-x"),
            origin_header="JOULE_CLIENT",
        )

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)
        self.assertEqual(_value_of(points[0]), 1)

    async def test_origin_unknown_when_header_missing(self) -> None:
        await self._run_executor(
            events=[{"status": "completed", "content": "done"}],
            claims=_StubClaims("tenant-y"),
            origin_header=None,
        )

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        attrs = _attrs_of(points[0])
        self.assertEqual(attrs["sap.ai.agent.trigger.type"], "unknown")

    async def test_metering_context_reset_after_request(self) -> None:
        await self._run_executor(
            events=[{"status": "completed", "content": "done"}],
            claims=_StubClaims("tenant-abc"),
            origin_header="JOULE_CLIENT",
        )

        from app.core.metering import get_metering_context

        ctx = get_metering_context()
        self.assertIsNone(ctx.claims)
        self.assertEqual(ctx.origin, "unknown")

    async def test_reports_even_on_exception(self) -> None:
        async def _raising_stream(q: object, c: object):
            async def _gen():
                if False:
                    yield
                raise RuntimeError("boom")

            return _gen()

        with patch.dict("os.environ", _patch_env()):
            with patch("app.agent_executor.parse_token") as parse_mock:
                parse_mock.return_value = _StubClaims("tenant-z")
                with patch("app.agent_executor.set_tenant_id"):
                    with patch("app.agent_executor.SupervisorAgent") as MockAgent:
                        instance = MockAgent.return_value

                        async def _stream(q: str, c: str):
                            raise RuntimeError("boom")
                            yield  # pragma: no cover

                        instance.stream = _stream
                        from app.agent_executor import AgentExecutor

                        executor = AgentExecutor.__new__(AgentExecutor)
                        executor._agent = instance
                        executor._heartbeat_interval = 100.0
                        ctx = _make_context(origin_header="JOULE_CLIENT")
                        eq = _make_event_queue()
                        with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                            updater = MockUpdater.return_value
                            updater.update_status = AsyncMock()
                            updater.add_artifact = AsyncMock()
                            updater.complete = AsyncMock()
                            from a2a.utils.errors import ServerError

                            with self.assertRaises(ServerError):
                                await executor.execute(ctx, eq)

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)

    async def test_step_counter_reset_in_finally_after_success(self) -> None:
        from app.core import metering

        call_log: list[str] = []
        real_report = metering.report_step_count
        real_reset = metering.reset_step_counter

        def report_spy(*, claims: object, origin: str) -> None:
            call_log.append("report_step_count")
            real_report(claims=claims, origin=origin)

        def reset_spy() -> None:
            call_log.append("reset_step_counter")
            real_reset()

        with patch("app.core.metering.report_step_count", report_spy):
            with patch("app.core.metering.reset_step_counter", reset_spy):
                await self._run_executor(
                    events=[{"status": "completed", "content": "done"}],
                    claims=_StubClaims("tenant-1"),
                    origin_header="JOULE_CLIENT",
                )

        finally_calls = [c for c in call_log if c == "reset_step_counter"]
        self.assertGreaterEqual(
            len(finally_calls),
            2,
            f"expected reset_step_counter at start AND in finally, got {call_log}",
        )
        self.assertEqual(
            call_log[-1],
            "reset_step_counter",
            f"last call must be reset_step_counter (in finally), got {call_log}",
        )
        self.assertIn("report_step_count", call_log)
        report_idx = call_log.index("report_step_count")
        self.assertGreater(
            len(call_log) - 1,
            report_idx,
            "reset_step_counter must run AFTER report_step_count in finally",
        )

    async def test_step_counter_reset_in_finally_after_exception(self) -> None:
        from app.core import metering

        call_log: list[str] = []
        real_reset = metering.reset_step_counter

        def reset_spy() -> None:
            call_log.append("reset_step_counter")
            real_reset()

        with patch("app.core.metering.reset_step_counter", reset_spy):
            with patch.dict("os.environ", _patch_env()):
                with patch("app.agent_executor.parse_token") as parse_mock:
                    parse_mock.return_value = _StubClaims("tenant-z")
                    with patch("app.agent_executor.set_tenant_id"):
                        with patch("app.agent_executor.SupervisorAgent") as MockAgent:
                            instance = MockAgent.return_value

                            async def _stream(q: str, c: str):
                                raise RuntimeError("boom")
                                yield  # pragma: no cover

                            instance.stream = _stream
                            from app.agent_executor import AgentExecutor

                            executor = AgentExecutor.__new__(AgentExecutor)
                            executor._agent = instance
                            executor._heartbeat_interval = 100.0
                            ctx = _make_context(origin_header="JOULE_CLIENT")
                            eq = _make_event_queue()
                            with patch("app.agent_executor.TaskUpdater") as MockUpdater:
                                updater = MockUpdater.return_value
                                updater.update_status = AsyncMock()
                                updater.add_artifact = AsyncMock()
                                updater.complete = AsyncMock()
                                from a2a.utils.errors import ServerError

                                with self.assertRaises(ServerError):
                                    await executor.execute(ctx, eq)

        self.assertGreaterEqual(
            len(call_log),
            2,
            f"expected reset_step_counter at start AND in finally, got {call_log}",
        )

    async def test_step_counter_isolated_between_sequential_requests(self) -> None:
        from app.core.metering import get_step_counter

        get_step_counter().record_tool_call("leaked_tool_from_prior_request")
        self.assertGreater(get_step_counter().get_total_steps(), 0)

        await self._run_executor(
            events=[{"status": "completed", "content": "done"}],
            claims=_StubClaims("tenant-2"),
            origin_header="JOULE_CLIENT",
        )

        self.assertEqual(get_step_counter().get_total_steps(), 0)


if __name__ == "__main__":
    unittest.main()
