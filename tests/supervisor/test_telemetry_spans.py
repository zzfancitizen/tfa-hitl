from __future__ import annotations

import json
import unittest
from contextvars import ContextVar
from unittest.mock import AsyncMock, MagicMock, patch


def _make_agent_with_graph(mock_result: dict) -> object:
    from app.supervisor.agent import SupervisorAgent

    mock_graph = MagicMock()
    mock_graph.ainvoke = AsyncMock(return_value=mock_result)

    with patch.object(SupervisorAgent, "__init__", lambda self, **kw: None):
        agent = SupervisorAgent()
        agent._context_id = MagicMock()
        agent._context_id.set = MagicMock(return_value="token")
        agent._context_id.reset = MagicMock()
        agent._enforcer = None
        agent.graph = mock_graph
        agent._active_dispatches = {}
        agent._case_contexts = {}
        agent._llm_call_count_var = ContextVar(
            "test_supervisor_llm_call_count", default=0
        )
        agent._tool_call_count_var = ContextVar(
            "test_supervisor_tool_call_count", default=0
        )

    def _get_limits() -> object:
        limits = MagicMock()
        limits.graph_recursion_limit = 25
        return limits

    agent._get_limits = _get_limits
    return agent


def _make_agent_for_stream() -> object:
    from app.supervisor.agent import SupervisorAgent
    from app.supervisor.dispatch_contract import NoopDispatchBackend

    mock_llm = MagicMock()
    mock_llm.bind_tools = MagicMock(return_value=mock_llm)
    return SupervisorAgent(
        llm=mock_llm,
        dispatch_backend=NoopDispatchBackend(),
    )


class SupervisorStreamSpanTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_uses_tracer_start_span_with_business_attrs(self) -> None:
        agent = _make_agent_for_stream()

        final_msg = MagicMock()
        final_msg.content = "Final response text"
        final_msg.tool_calls = []

        async def fake_astream_events(inputs, config, version="v2"):
            return
            yield  # pragma: no cover

        agent.graph.astream_events = fake_astream_events

        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch(
            "app.core.observability.trace.get_tracer", return_value=fake_tracer
        ) as mock_get_tracer:
            events = []
            async for evt in agent.stream("hello", "ctx-1"):
                events.append(evt)

        mock_get_tracer.assert_called()
        fake_tracer.start_span.assert_called_once()
        kwargs = fake_tracer.start_span.call_args.kwargs
        attrs = kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.agent.name"), "supervisor")
        self.assertEqual(attrs.get("gen_ai.conversation.id"), "ctx-1")

        attr_keys: set[str] = set()
        for c in fake_span.set_attribute.call_args_list:
            if c.args:
                attr_keys.add(c.args[0])
        self.assertIn("agent.name", attr_keys)
        self.assertIn("response.length", attr_keys)
        self.assertIn("agent.call_count", attr_keys)
        self.assertIn("tool.call_count", attr_keys)

    async def test_stream_does_not_attach_span_to_current_context(self) -> None:
        """Regression: invoke_agent_span attaches a ContextVar token via
        start_as_current_span; that token cannot be safely reset across
        asyncio Task boundaries when the async generator's finally block
        runs on a different Task than start(). The generator path must
        bypass invoke_agent_span entirely and use tracer.start_span,
        which does NOT attach to current-context."""
        agent = _make_agent_for_stream()

        async def fake_astream_events(inputs, config, version="v2"):
            return
            yield  # pragma: no cover

        agent.graph.astream_events = fake_astream_events

        final_msg = MagicMock()
        final_msg.content = "ok"
        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with (
            patch("app.core.observability.invoke_agent_span") as mock_invoke_agent_span,
            patch("app.core.observability.trace.get_tracer", return_value=fake_tracer),
        ):
            async for _ in agent.stream("hello", "ctx-propagate"):
                pass

        mock_invoke_agent_span.assert_not_called()
        fake_tracer.start_as_current_span.assert_not_called()
        fake_tracer.start_span.assert_called_once()

    async def test_stream_sets_business_attrs_on_recursion_error(self) -> None:
        agent = _make_agent_for_stream()

        async def raising_astream_events(inputs, config, version="v2"):
            raise RecursionError("simulated graph recursion limit")
            yield  # pragma: no cover

        agent.graph.astream_events = raising_astream_events

        final_msg = MagicMock()
        final_msg.content = "Partial response"
        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            events = []
            async for evt in agent.stream("hello", "ctx-recursion"):
                events.append(evt)

        attr_keys: set[str] = set()
        for c in fake_span.set_attribute.call_args_list:
            if c.args:
                attr_keys.add(c.args[0])
        self.assertIn("agent.name", attr_keys)
        self.assertIn("agent.call_count", attr_keys)
        self.assertIn("tool.call_count", attr_keys)
        self.assertIn("response.length", attr_keys)

    async def test_stream_recursion_error_records_error_status_on_span(self) -> None:
        agent = _make_agent_for_stream()

        async def raising_astream_events(inputs, config, version="v2"):
            raise RecursionError("simulated graph recursion limit")
            yield  # pragma: no cover

        agent.graph.astream_events = raising_astream_events

        final_msg = MagicMock()
        final_msg.content = "Partial response"
        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        fake_span = MagicMock()
        fake_tracer = MagicMock()
        fake_tracer.start_span = MagicMock(return_value=fake_span)

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            events = []
            async for evt in agent.stream("hello", "ctx-recursion-status"):
                events.append(evt)

        # Verify the span is marked ERROR via set_status + record_exception
        # (replaces the previous CM-based __exit__ exc_type assertion).
        fake_span.set_status.assert_called()
        from opentelemetry.trace import StatusCode

        status_codes = [
            c.args[0].status_code
            for c in fake_span.set_status.call_args_list
            if c.args and hasattr(c.args[0], "status_code")
        ]
        self.assertIn(StatusCode.ERROR, status_codes)
        fake_span.record_exception.assert_called()
        recorded_exc = fake_span.record_exception.call_args.args[0]
        self.assertIsInstance(recorded_exc, RecursionError)
        fake_span.end.assert_called()

    async def test_stream_recursion_error_recovery_propagates_cancellation(
        self,
    ) -> None:
        """Inner try/except in RecursionError recovery must NOT swallow
        ``asyncio.CancelledError``.

        Regression guard for review finding H1: the fallback-envelope inner
        block previously used ``except BaseException`` which catches
        ``asyncio.CancelledError`` (a BaseException since 3.8) and assigns
        ``recovered_envelope_json = None``, breaking cooperative cancellation
        — the cancel is eaten and execution falls through to the success
        ``yield AgentStreamEvent(status=completed, ...)``. This test forces
        ``aget_state`` to raise ``CancelledError`` ONLY inside the recovery
        branch (the supervisor calls ``aget_state`` twice: once at stream
        entry to capture prior_count, then again inside ``except
        RecursionError`` to recover the fallback envelope). The first call
        must return a valid state so we reach the recovery branch; the
        second call raises CancelledError. The test then asserts the
        cancellation propagates out of ``stream()``.
        """
        import asyncio as _asyncio

        agent = _make_agent_for_stream()

        async def raising_astream_events(inputs, config, version="v2"):
            raise RecursionError("simulated graph recursion limit")
            yield  # pragma: no cover

        agent.graph.astream_events = raising_astream_events

        # First aget_state call (prior_count probe) must succeed; the second
        # call (inside the RecursionError recovery branch) raises
        # CancelledError so we exercise the inner try/except.
        first_state = MagicMock()
        first_state.values = {"messages": []}
        agent.graph.aget_state = AsyncMock(
            side_effect=[first_state, _asyncio.CancelledError("client cancelled")]
        )

        with self.assertRaises(_asyncio.CancelledError):
            async for _ in agent.stream("hello", "ctx-cancelled"):
                pass


class SupervisorInvokeAsyncSpanTests(unittest.IsolatedAsyncioTestCase):
    async def test_invoke_async_uses_invoke_agent_span(self) -> None:
        from langchain_core.messages import AIMessage

        msg = AIMessage(content=json.dumps({"status": "completed", "message": "ok"}))
        mock_result = {"messages": [msg]}
        agent = _make_agent_with_graph(mock_result)

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch(
            "app.core.observability.invoke_agent_span", return_value=fake_cm
        ) as mock_helper:
            await agent._invoke_async("hello", "ctx-1")

        mock_helper.assert_called_once()
        kwargs = mock_helper.call_args.kwargs
        self.assertEqual(kwargs["agent_name"], "supervisor")
        self.assertEqual(kwargs["conversation_id"], "ctx-1")

        attr_keys: set[str] = set()
        for c in fake_span.set_attribute.call_args_list:
            if c.args:
                attr_keys.add(c.args[0])
        self.assertIn("agent.name", attr_keys)
        self.assertIn("response.length", attr_keys)
        self.assertIn("agent.call_count", attr_keys)
        self.assertIn("tool.call_count", attr_keys)

    async def test_invoke_async_records_business_attrs_when_ainvoke_raises(
        self,
    ) -> None:
        from app.supervisor.agent import SupervisorAgent

        mock_graph = MagicMock()
        mock_graph.ainvoke = AsyncMock(side_effect=RuntimeError("boom"))

        with patch.object(SupervisorAgent, "__init__", lambda self, **kw: None):
            agent = SupervisorAgent()
            agent._context_id = MagicMock()
            agent._context_id.set = MagicMock(return_value="token")
            agent._context_id.reset = MagicMock()
            agent._enforcer = None
            agent.graph = mock_graph
            agent._active_dispatches = {}
            agent._case_contexts = {}
            agent._llm_call_count_var = ContextVar(
                "test_supervisor_llm_call_count_inline", default=0
            )
            agent._tool_call_count_var = ContextVar(
                "test_supervisor_tool_call_count_inline", default=0
            )

        def _get_limits() -> object:
            limits = MagicMock()
            limits.graph_recursion_limit = 25
            return limits

        agent._get_limits = _get_limits

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch("app.core.observability.invoke_agent_span", return_value=fake_cm):
            with self.assertRaises(RuntimeError):
                await agent._invoke_async("hello", "ctx-fail")

        attrs: dict[str, str] = {}
        for c in fake_span.set_attribute.call_args_list:
            if len(c.args) == 2:
                attrs[c.args[0]] = c.args[1]
        self.assertEqual(attrs.get("agent.name"), "supervisor")
        self.assertEqual(attrs.get("response.length"), "0")
        self.assertIn("agent.call_count", attrs)
        self.assertIn("tool.call_count", attrs)


if __name__ == "__main__":
    unittest.main()
