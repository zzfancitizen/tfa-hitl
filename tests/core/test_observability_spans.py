from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch


class TestTrackAgentInvocation(unittest.IsolatedAsyncioTestCase):
    async def test_calls_invoke_agent_span(self) -> None:
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch.object(
            obs, "invoke_agent_span", return_value=fake_cm
        ) as mock_helper:
            async with obs.track_agent_invocation(
                agent_name="supervisor", context_id="ctx-1"
            ):
                pass

        mock_helper.assert_called_once()
        kwargs = mock_helper.call_args.kwargs
        self.assertEqual(kwargs["agent_name"], "supervisor")
        self.assertEqual(kwargs["conversation_id"], "ctx-1")
        self.assertIn("provider", kwargs)


class TestTrackLlmCall(unittest.IsolatedAsyncioTestCase):
    async def test_calls_chat_span_and_sets_agent_name(self) -> None:
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch.object(obs, "chat_span", return_value=fake_cm) as mock_helper:
            async with obs.track_llm_call(
                model="anthropic--claude-4-sonnet",
                context_id="ctx-1",
                agent_name="supervisor",
            ):
                pass

        mock_helper.assert_called_once()
        kwargs = mock_helper.call_args.kwargs
        self.assertEqual(kwargs["model"], "anthropic--claude-4-sonnet")
        self.assertEqual(kwargs["conversation_id"], "ctx-1")
        fake_span.set_attribute.assert_any_call("gen_ai.agent.name", "supervisor")

    async def test_propagates_exceptions(self) -> None:
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch.object(obs, "chat_span", return_value=fake_cm):
            with self.assertRaises(RuntimeError):
                async with obs.track_llm_call(
                    model="m", context_id="c", agent_name="a"
                ):
                    raise RuntimeError("boom")

        fake_cm.__exit__.assert_called_once()


class TestTrackAgentInvocationGenerator(unittest.TestCase):
    def test_generator_starts_span_via_tracer_start_span(self) -> None:
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor", context_id="ctx-1"
            )
            tracker.start()
            tracker.finish()

        fake_tracer.start_span.assert_called_once()
        attrs = fake_tracer.start_span.call_args.kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.agent.name"), "supervisor")
        self.assertEqual(attrs.get("gen_ai.conversation.id"), "ctx-1")


class TestTrackOperationBackwardsCompat(unittest.IsolatedAsyncioTestCase):
    async def test_default_still_uses_invoke_agent_overlay(self) -> None:
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch.object(obs, "context_overlay", return_value=fake_cm) as mock_co:
            async with obs.track_operation("request_lifecycle", context_id="x"):
                pass

        mock_co.assert_called_once()
        args = mock_co.call_args.args
        self.assertEqual(args[0], obs.GenAIOperation.INVOKE_AGENT)


if __name__ == "__main__":
    unittest.main()
