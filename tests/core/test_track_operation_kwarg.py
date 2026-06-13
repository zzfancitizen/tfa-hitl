from __future__ import annotations

import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch


class TrackOperationKwargTests(unittest.IsolatedAsyncioTestCase):
    """G7: track_operation must allow overriding the GenAIOperation kind, including None."""

    async def test_track_operation_default_uses_invoke_agent(self) -> None:
        from app.core import observability
        from sap_cloud_sdk.core.telemetry import GenAIOperation

        captured: dict[str, object] = {}

        @contextmanager
        def fake_context_overlay(op: object, **kwargs: object):
            captured["op"] = op
            captured.update(kwargs)
            yield MagicMock()

        with patch.object(
            observability, "context_overlay", side_effect=fake_context_overlay
        ):
            async with observability.track_operation("x"):
                pass

        self.assertIs(captured["op"], GenAIOperation.INVOKE_AGENT)

    async def test_track_operation_with_operation_kwarg_uses_passed_value(
        self,
    ) -> None:
        from app.core import observability
        from sap_cloud_sdk.core.telemetry import GenAIOperation

        captured: dict[str, object] = {}

        @contextmanager
        def fake_context_overlay(op: object, **kwargs: object):
            captured["op"] = op
            captured.update(kwargs)
            yield MagicMock()

        with patch.object(
            observability, "context_overlay", side_effect=fake_context_overlay
        ):
            async with observability.track_operation(
                "x", operation=GenAIOperation.EXECUTE_TOOL
            ):
                pass

        self.assertIs(captured["op"], GenAIOperation.EXECUTE_TOOL)

    async def test_track_operation_with_operation_none_skips_context_overlay(
        self,
    ) -> None:
        from app.core import observability

        co_called: list[bool] = []

        @contextmanager
        def fake_context_overlay(*args: object, **kwargs: object):
            co_called.append(True)
            yield MagicMock()

        fake_span = MagicMock()
        fake_span_cm = MagicMock()
        fake_span_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_span_cm.__exit__ = MagicMock(return_value=False)
        fake_tracer = MagicMock()
        fake_tracer.start_as_current_span = MagicMock(return_value=fake_span_cm)

        with (
            patch.object(
                observability, "context_overlay", side_effect=fake_context_overlay
            ),
            patch("app.core.observability.trace.get_tracer", return_value=fake_tracer),
        ):
            async with observability.track_operation("x", operation=None) as span:
                self.assertIs(span, fake_span)

        self.assertEqual(co_called, [])
        fake_tracer.start_as_current_span.assert_called_once()

    def test_track_operation_sync_with_operation_none_skips_context_overlay(
        self,
    ) -> None:
        from app.core import observability

        co_called: list[bool] = []

        @contextmanager
        def fake_context_overlay(*args: object, **kwargs: object):
            co_called.append(True)
            yield MagicMock()

        fake_span = MagicMock()
        fake_span_cm = MagicMock()
        fake_span_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_span_cm.__exit__ = MagicMock(return_value=False)
        fake_tracer = MagicMock()
        fake_tracer.start_as_current_span = MagicMock(return_value=fake_span_cm)

        with (
            patch.object(
                observability, "context_overlay", side_effect=fake_context_overlay
            ),
            patch("app.core.observability.trace.get_tracer", return_value=fake_tracer),
        ):
            with observability.track_operation_sync("x", operation=None) as span:
                self.assertIs(span, fake_span)

        self.assertEqual(co_called, [])
        fake_tracer.start_as_current_span.assert_called_once()


if __name__ == "__main__":
    unittest.main()
