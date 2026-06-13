from __future__ import annotations

import inspect
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch


class PropagateAndProviderTests(unittest.IsolatedAsyncioTestCase):
    """G3 + G4: invoke_agent_span helpers must pass propagate=True and accept provider."""

    async def test_track_agent_invocation_passes_propagate_true(self) -> None:
        from app.core import observability

        captured_kwargs: dict[str, object] = {}

        @contextmanager
        def fake_invoke_agent_span(*args: object, **kwargs: object):
            captured_kwargs.update(kwargs)
            captured_kwargs["__positional__"] = args
            yield MagicMock()

        with patch.object(
            observability, "invoke_agent_span", side_effect=fake_invoke_agent_span
        ):
            async with observability.track_agent_invocation(
                agent_name="x", context_id="y"
            ):
                pass

        self.assertEqual(captured_kwargs.get("propagate"), True)

    async def test_track_agent_invocation_passes_provider_kwarg(self) -> None:
        from app.core import observability

        captured_kwargs: dict[str, object] = {}

        @contextmanager
        def fake_invoke_agent_span(*args: object, **kwargs: object):
            captured_kwargs.update(kwargs)
            captured_kwargs["__positional__"] = args
            yield MagicMock()

        with patch.object(
            observability, "invoke_agent_span", side_effect=fake_invoke_agent_span
        ):
            async with observability.track_agent_invocation(
                agent_name="x", context_id="y", provider="anthropic"
            ):
                pass

        provider_value = captured_kwargs.get("provider")
        if provider_value is None:
            positional = captured_kwargs.get("__positional__", ())
            self.assertTrue(positional)
            provider_value = positional[0] if positional else None
        self.assertEqual(provider_value, "anthropic")

    async def test_agent_invocation_generator_uses_tracer_start_span_with_provider(
        self,
    ) -> None:
        """The generator path must bypass invoke_agent_span entirely and
        call tracer.start_span directly. This avoids two independent
        ContextVar token-reset hazards across asyncio Tasks:
          1. SDK's _propagated_attrs_var (was opted out via propagate=False)
          2. OTel's current_context (set by start_as_current_span)
        Provider must still be threaded onto the span as
        gen_ai.provider.name.
        """
        from app.core import observability

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with (
            patch.object(observability, "invoke_agent_span") as mock_helper,
            patch("app.core.observability.trace.get_tracer", return_value=fake_tracer),
        ):
            tracker = observability.track_agent_invocation_generator(
                agent_name="x", context_id="y", provider="openai"
            )
            tracker.start()
            tracker.finish()

        mock_helper.assert_not_called()
        fake_tracer.start_span.assert_called_once()
        attrs = fake_tracer.start_span.call_args.kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.provider.name"), "openai")


class InvokeAgentSpanSignatureTests(unittest.TestCase):
    """Guard against SDK downgrades that drop the `propagate` kwarg.

    The other tests in this module patch `invoke_agent_span`, so they
    silently pass even when the installed SDK lacks `propagate=`. This
    test asserts against the real installed wheel to catch a stale
    `requirements.txt` pin (or any future SDK that renames/removes the
    parameter) before the image ships to Docker.
    """

    def test_sdk_invoke_agent_span_accepts_propagate_kwarg(self) -> None:
        from sap_cloud_sdk.core.telemetry import invoke_agent_span

        sig = inspect.signature(invoke_agent_span)
        self.assertIn(
            "propagate",
            sig.parameters,
            f"Installed sap-cloud-sdk lacks `propagate=` on "
            f"invoke_agent_span (signature: {sig}); requirements.txt "
            f"pin is too old (need >= 0.13.0).",
        )


if __name__ == "__main__":
    unittest.main()
