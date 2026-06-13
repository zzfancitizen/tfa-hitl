from __future__ import annotations

import asyncio
import unittest
from typing import AsyncGenerator

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)


class _ListExporter(SpanExporter):
    """Collects finished spans in a list for test assertions."""

    def __init__(self) -> None:
        self.spans: list[object] = []

    def export(self, spans: object) -> SpanExportResult:
        self.spans.extend(spans)  # type: ignore[arg-type]
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass

    def get_finished_spans(self) -> list[object]:
        return list(self.spans)


def _setup_tracer() -> tuple[TracerProvider, _ListExporter]:
    # OpenTelemetry's global provider is a set-once singleton (ProxyTracerProvider).
    # The SDK exposes no public API to reset it between tests.  Resetting the
    # internal `_done` flag on the underlying _Once guard is the only way to
    # allow each test class to install a fresh TracerProvider and have spans
    # captured by a per-test _ListExporter.  This is a known testing limitation
    # of the OpenTelemetry Python SDK (see open-telemetry/opentelemetry-python#1484).
    trace._TRACER_PROVIDER_SET_ONCE._done = False  # type: ignore[attr-defined]
    exporter = _ListExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return provider, exporter


class TestTrackOperationSuccess(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    async def test_creates_span_with_correct_name(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("test_op", context_id="ctx-1"):
            pass

        spans = self._exporter.get_finished_spans()
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].name, "test_op")

    async def test_sets_context_id_attribute(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("op", context_id="ctx-42"):
            pass

        span = self._exporter.get_finished_spans()[0]
        self.assertEqual(span.attributes["context_id"], "ctx-42")

    async def test_sets_additional_attributes(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("op", context_id="c", agent_name="supervisor"):
            pass

        span = self._exporter.get_finished_spans()[0]
        self.assertEqual(span.attributes["agent_name"], "supervisor")

    async def test_sets_duration_ms_attribute(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("op", context_id="c"):
            pass

        span = self._exporter.get_finished_spans()[0]
        duration = float(span.attributes["duration_ms"])
        self.assertGreaterEqual(duration, 0)

    async def test_logs_operation_completed(self) -> None:
        from app.core.observability import track_operation

        with self.assertLogs("app.core.observability", level="INFO") as cm:
            async with track_operation("my_op", context_id="ctx-1"):
                pass

        self.assertTrue(any("operation.completed" in msg for msg in cm.output))

    async def test_yields_span_object(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("op", context_id="c") as span:
            span.set_attribute("custom_key", "custom_val")

        finished = self._exporter.get_finished_spans()[0]
        self.assertEqual(finished.attributes["custom_key"], "custom_val")


class TestTrackOperationFailure(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    async def test_propagates_exception(self) -> None:
        from app.core.observability import track_operation

        with self.assertRaises(ValueError):
            async with track_operation("op", context_id="c"):
                raise ValueError("boom")

    async def test_records_exception_on_span(self) -> None:
        from app.core.observability import track_operation

        with self.assertRaises(RuntimeError):
            async with track_operation("op", context_id="c"):
                raise RuntimeError("fail")

        span = self._exporter.get_finished_spans()[0]
        from opentelemetry.trace import StatusCode

        self.assertEqual(span.status.status_code, StatusCode.ERROR)

    async def test_sets_duration_ms_on_error(self) -> None:
        from app.core.observability import track_operation

        with self.assertRaises(RuntimeError):
            async with track_operation("op", context_id="c"):
                raise RuntimeError("x")

        span = self._exporter.get_finished_spans()[0]
        duration = float(span.attributes["duration_ms"])
        self.assertGreaterEqual(duration, 0)

    async def test_logs_operation_failed(self) -> None:
        from app.core.observability import track_operation

        with self.assertLogs("app.core.observability", level="ERROR") as cm:
            with self.assertRaises(ValueError):
                async with track_operation("fail_op", context_id="c"):
                    raise ValueError("test-err")

        self.assertTrue(any("operation.failed" in msg for msg in cm.output))


class TestTrackOperationDuration(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    async def test_duration_reflects_actual_time(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("slow_op", context_id="c"):
            await asyncio.sleep(0.05)

        span = self._exporter.get_finished_spans()[0]
        duration = float(span.attributes["duration_ms"])
        self.assertGreaterEqual(duration, 45)


class TestTrackOperationDefaults(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    async def test_empty_context_id_default(self) -> None:
        from app.core.observability import track_operation

        async with track_operation("op"):
            pass

        span = self._exporter.get_finished_spans()[0]
        self.assertEqual(span.attributes["context_id"], "")


class TestTrackOperationSyncSuccess(unittest.TestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    def test_creates_span_with_correct_name(self) -> None:
        from app.core.observability import track_operation_sync

        with track_operation_sync("sync_op", context_id="c"):
            pass

        spans = self._exporter.get_finished_spans()
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].name, "sync_op")

    def test_sets_duration_ms_attribute(self) -> None:
        from app.core.observability import track_operation_sync

        with track_operation_sync("sync_op", context_id="c"):
            pass

        span = self._exporter.get_finished_spans()[0]
        duration = float(span.attributes["duration_ms"])
        self.assertGreaterEqual(duration, 0)

    def test_logs_operation_completed(self) -> None:
        from app.core.observability import track_operation_sync

        with self.assertLogs("app.core.observability", level="INFO") as cm:
            with track_operation_sync("sync_op", context_id="c"):
                pass

        self.assertTrue(any("operation.completed" in msg for msg in cm.output))


class TestTrackOperationSyncFailure(unittest.TestCase):
    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    def test_propagates_exception(self) -> None:
        from app.core.observability import track_operation_sync

        with self.assertRaises(ValueError):
            with track_operation_sync("op", context_id="c"):
                raise ValueError("sync-boom")

    def test_records_exception_on_span(self) -> None:
        from app.core.observability import track_operation_sync

        with self.assertRaises(RuntimeError):
            with track_operation_sync("op", context_id="c"):
                raise RuntimeError("sync-fail")

        span = self._exporter.get_finished_spans()[0]
        from opentelemetry.trace import StatusCode

        self.assertEqual(span.status.status_code, StatusCode.ERROR)

    def test_logs_operation_failed(self) -> None:
        from app.core.observability import track_operation_sync

        with self.assertLogs("app.core.observability", level="ERROR") as cm:
            with self.assertRaises(ValueError):
                with track_operation_sync("fail_op", context_id="c"):
                    raise ValueError("err")

        self.assertTrue(any("operation.failed" in msg for msg in cm.output))


class TestTrackOperationGenerator(unittest.IsolatedAsyncioTestCase):
    """Tests for track_operation_generator — safe to use in async generators."""

    def setUp(self) -> None:
        self._provider, self._exporter = _setup_tracer()

    def tearDown(self) -> None:
        self._provider.shutdown()

    async def test_creates_span_with_correct_name(self) -> None:
        from app.core.observability import track_operation_generator

        tracker = track_operation_generator("gen_op", context_id="ctx-1")
        span = tracker.start()
        tracker.finish()

        spans = self._exporter.get_finished_spans()
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].name, "gen_op")

    async def test_sets_context_id_attribute(self) -> None:
        from app.core.observability import track_operation_generator

        tracker = track_operation_generator("op", context_id="ctx-99")
        tracker.start()
        tracker.finish()

        span = self._exporter.get_finished_spans()[0]
        self.assertEqual(span.attributes["context_id"], "ctx-99")

    async def test_sets_duration_ms(self) -> None:
        from app.core.observability import track_operation_generator

        tracker = track_operation_generator("op", context_id="c")
        tracker.start()
        await asyncio.sleep(0.03)
        tracker.finish()

        span = self._exporter.get_finished_spans()[0]
        duration = float(span.attributes["duration_ms"])
        self.assertGreaterEqual(duration, 25)

    async def test_logs_operation_completed(self) -> None:
        from app.core.observability import track_operation_generator

        with self.assertLogs("app.core.observability", level="INFO") as cm:
            tracker = track_operation_generator("gen_op", context_id="c")
            tracker.start()
            tracker.finish()

        self.assertTrue(any("operation.completed" in msg for msg in cm.output))

    async def test_finish_with_error(self) -> None:
        from app.core.observability import track_operation_generator

        tracker = track_operation_generator("op", context_id="c")
        tracker.start()
        tracker.finish(error=RuntimeError("oops"))

        span = self._exporter.get_finished_spans()[0]
        from opentelemetry.trace import StatusCode

        self.assertEqual(span.status.status_code, StatusCode.ERROR)

    async def test_logs_operation_failed_on_error(self) -> None:
        from app.core.observability import track_operation_generator

        with self.assertLogs("app.core.observability", level="ERROR") as cm:
            tracker = track_operation_generator("fail_op", context_id="c")
            tracker.start()
            tracker.finish(error=ValueError("bad"))

        self.assertTrue(any("operation.failed" in msg for msg in cm.output))

    async def test_safe_across_yield_boundary(self) -> None:
        """Simulates the async generator pattern that caused the original bug."""
        from app.core.observability import track_operation_generator

        async def my_generator() -> AsyncGenerator[str, None]:
            tracker = track_operation_generator("gen_stream", context_id="c")
            tracker.start()
            try:
                yield "event-1"
                await asyncio.sleep(0.01)
                yield "event-2"
            finally:
                tracker.finish()

        events = [ev async for ev in my_generator()]
        self.assertEqual(events, ["event-1", "event-2"])

        spans = self._exporter.get_finished_spans()
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].name, "gen_stream")


if __name__ == "__main__":
    unittest.main()
