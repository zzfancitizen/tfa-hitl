from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch


class GeneratorTrackerNoContextAttachTests(unittest.TestCase):
    """Bug fix: OTel `current_context` token reset across asyncio Tasks.

    The supervisor stream() is an async generator. Tokens set inside
    `invoke_agent_span.__enter__` (specifically the inner
    `tracer.start_as_current_span` -> `use_span` -> `context_api.attach`)
    belong to the asyncio Context active at start(). LangGraph's
    astream_events spawns sub-Tasks with copied Contexts. By the time
    GeneratorExit triggers tracker.finish() -> __exit__, we are running
    in a different Context. ContextVar.reset(token) raises ValueError;
    OTel logs "Failed to detach context" ERROR.

    Fix: rewrite _AgentInvocationTracker to bypass invoke_agent_span CM
    entirely and use tracer.start_span(...) (does NOT attach to current
    context) + span.end(), mirroring the existing _OperationTracker
    pattern. Manually set the GenAI semantic-convention attrs.
    """

    def test_generator_tracker_does_not_call_invoke_agent_span_cm(self) -> None:
        """The generator path must NOT invoke the SDK's context-managed
        invoke_agent_span helper, since its inner start_as_current_span
        attaches a ContextVar token that cannot be safely reset across
        Task boundaries."""
        from app.core import observability as obs

        with patch.object(obs, "invoke_agent_span") as mock_helper:
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor",
                context_id="ctx-1",
                provider="anthropic",
            )
            tracker.start()
            tracker.finish()

        mock_helper.assert_not_called()

    def test_generator_tracker_uses_tracer_start_span(self) -> None:
        """Must use tracer.start_span (no current-context attach), NOT
        tracer.start_as_current_span (which attaches a token)."""
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)
        fake_tracer.start_as_current_span = MagicMock()

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor",
                context_id="ctx-1",
                provider="anthropic",
            )
            tracker.start()
            tracker.finish()

        fake_tracer.start_span.assert_called_once()
        fake_tracer.start_as_current_span.assert_not_called()
        args, kwargs = fake_tracer.start_span.call_args
        span_name = args[0] if args else kwargs.get("name")
        self.assertEqual(span_name, "invoke_agent supervisor")

    def test_generator_tracker_sets_genai_semantic_attrs(self) -> None:
        """The span attributes must include the GenAI semantic-convention
        attrs that invoke_agent_span would have set."""
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor",
                context_id="ctx-1",
                provider="anthropic",
            )
            tracker.start()

        kwargs = fake_tracer.start_span.call_args.kwargs
        attrs = kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.operation.name"), "invoke_agent")
        self.assertEqual(attrs.get("gen_ai.provider.name"), "anthropic")
        self.assertEqual(attrs.get("gen_ai.agent.name"), "supervisor")
        self.assertEqual(attrs.get("gen_ai.conversation.id"), "ctx-1")

    def test_generator_tracker_finish_calls_span_end(self) -> None:
        """finish() must call span.end() to close the span. It must NOT
        rely on a context-manager __exit__ that would call detach()."""
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor",
                context_id="ctx-1",
                provider="anthropic",
            )
            tracker.start()
            tracker.finish()

        fake_span.end.assert_called_once()

    def test_generator_tracker_finish_records_error(self) -> None:
        """When finish(error=exc) is called, the span must be marked as
        ERROR status and the exception recorded before .end() is called."""
        from app.core import observability as obs

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        exc = RecursionError("simulated")

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            tracker = obs.track_agent_invocation_generator(
                agent_name="supervisor",
                context_id="ctx-err",
                provider="anthropic",
            )
            tracker.start()
            tracker.finish(error=exc)

        fake_span.set_status.assert_called_once()
        status_arg = fake_span.set_status.call_args.args[0]
        from opentelemetry.trace import StatusCode

        self.assertEqual(status_arg.status_code, StatusCode.ERROR)
        fake_span.record_exception.assert_called_once_with(exc)
        fake_span.end.assert_called_once()


if __name__ == "__main__":
    unittest.main()
