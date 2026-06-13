from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_agent_for_stream(primary_model: str) -> object:
    from app.supervisor.agent import SupervisorAgent
    from app.supervisor.dispatch_contract import NoopDispatchBackend

    mock_llm = MagicMock()
    mock_llm.bind_tools = MagicMock(return_value=mock_llm)
    mock_llm._primary_model = primary_model
    mock_llm.model = primary_model
    return SupervisorAgent(
        llm=mock_llm,
        dispatch_backend=NoopDispatchBackend(),
    )


class SupervisorProviderAttributionTests(unittest.IsolatedAsyncioTestCase):
    """G3: derived provider must reach the parent span (as
    gen_ai.provider.name) based on the model name. The supervisor
    stream() path now uses tracer.start_span directly (not
    invoke_agent_span) to avoid ContextVar token reset across asyncio
    Tasks; the provider is set as a span attribute by
    _AgentInvocationTracker.start()."""

    async def test_supervisor_passes_anthropic_provider_when_using_claude(
        self,
    ) -> None:
        agent = _make_agent_for_stream("anthropic--claude-sonnet-4")

        final_msg = MagicMock()
        final_msg.content = "ok"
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

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            async for _ in agent.stream("hello", "ctx-1"):
                pass

        fake_tracer.start_span.assert_called_once()
        attrs = fake_tracer.start_span.call_args.kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.provider.name"), "anthropic")

    async def test_supervisor_passes_openai_provider_when_using_gpt(self) -> None:
        agent = _make_agent_for_stream("openai--gpt-4o")

        final_msg = MagicMock()
        final_msg.content = "ok"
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

        with patch("app.core.observability.trace.get_tracer", return_value=fake_tracer):
            async for _ in agent.stream("hello", "ctx-2"):
                pass

        fake_tracer.start_span.assert_called_once()
        attrs = fake_tracer.start_span.call_args.kwargs.get("attributes", {})
        self.assertEqual(attrs.get("gen_ai.provider.name"), "openai")


if __name__ == "__main__":
    unittest.main()
