from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_mock_llm(responses: list[str]):
    """Return a mock LLM that yields successive string responses."""
    from langchain_core.messages import AIMessage

    call_count = 0

    async def ainvoke(messages, **kwargs):
        nonlocal call_count
        msg = responses[call_count % len(responses)]
        call_count += 1
        return AIMessage(content=msg)

    mock = MagicMock()
    mock.ainvoke = ainvoke
    mock.bind_tools = MagicMock(return_value=mock)
    return mock


def _make_agent(llm):
    from app.supervisor.agent import SupervisorAgent
    from app.core.skill_loader import RuntimeSkillLoader

    app_dir = REPO_ROOT / "app"
    loader = RuntimeSkillLoader()
    loader.load_skill_roots(
        [
            ("supervisor_local", app_dir / "supervisor" / "skills"),
            ("shared", app_dir / "common" / "skills"),
        ]
    )
    return SupervisorAgent(llm=llm, skill_loader=loader)


class MemoryPersistenceTests(unittest.IsolatedAsyncioTestCase):
    """Conversation memory is persisted across turns for the same context_id."""

    async def test_memory_persists_across_turns_same_context(self) -> None:
        """Second turn must see first-turn messages in the graph state."""
        llm = _make_mock_llm(
            ["Hello, I'm ready to help.", "I remember you asked before."]
        )
        agent = _make_agent(llm)

        ctx = "ctx-memory-001"

        # First turn
        events1 = [e async for e in agent.stream("What is my account balance?", ctx)]
        self.assertEqual(events1[-1]["status"], "completed")

        # Second turn — same context_id
        events2 = [e async for e in agent.stream("Can you repeat what I asked?", ctx)]
        self.assertEqual(events2[-1]["status"], "completed")

        # Verify state was persisted: graph checkpoint for this thread must exist
        config = {"configurable": {"thread_id": ctx}}
        state = await agent.graph.aget_state(config)
        messages = state.values.get("messages", [])

        # Must have accumulated: system + Q1 + A1 + Q2 + A2 = at least 4 messages
        # (system message may or may not be in state depending on guard, but
        #  both human messages and both AI responses must be present)
        human_messages = [m for m in messages if m.__class__.__name__ == "HumanMessage"]
        ai_messages = [m for m in messages if m.__class__.__name__ == "AIMessage"]
        self.assertEqual(2, len(human_messages), "Both human turns must be in state")
        self.assertEqual(2, len(ai_messages), "Both AI responses must be in state")

    async def test_different_contexts_are_isolated(self) -> None:
        """Messages from context A must not appear in context B."""
        llm = _make_mock_llm(["Response A.", "Response B."])
        agent = _make_agent(llm)

        ctx_a = "ctx-isolation-A"
        ctx_b = "ctx-isolation-B"

        # Invoke context A
        await agent._invoke_async("Tell me about FX deals", ctx_a)

        # Invoke context B (different context)
        await agent._invoke_async("List my open trades", ctx_b)

        # State for B must contain only B's messages
        config_b = {"configurable": {"thread_id": ctx_b}}
        state_b = await agent.graph.aget_state(config_b)
        messages_b = state_b.values.get("messages", [])

        human_msgs_b = [m for m in messages_b if m.__class__.__name__ == "HumanMessage"]
        # B's thread must contain exactly B's query, not A's query
        contents_b = [m.content for m in human_msgs_b]
        self.assertIn("List my open trades", contents_b)
        self.assertNotIn("Tell me about FX deals", contents_b)

    async def test_invoke_also_uses_memory(self) -> None:
        """invoke() / _invoke_async() must also participate in memory."""
        llm = _make_mock_llm(["First answer.", "Second answer."])
        agent = _make_agent(llm)

        ctx = "ctx-invoke-001"

        await agent._invoke_async("First question", ctx)
        await agent._invoke_async("Second question", ctx)

        config = {"configurable": {"thread_id": ctx}}
        state = await agent.graph.aget_state(config)
        messages = state.values.get("messages", [])

        human_messages = [m for m in messages if m.__class__.__name__ == "HumanMessage"]
        self.assertEqual(2, len(human_messages), "Both invoke turns must be in state")
        contents = [m.content for m in human_messages]
        self.assertIn("First question", contents)
        self.assertIn("Second question", contents)


class GeneratorCloseTests(unittest.IsolatedAsyncioTestCase):
    """Closing the stream() generator mid-flight must not raise ValueError."""

    async def test_stream_generator_close_does_not_raise(self) -> None:
        llm = _make_mock_llm(["Hello."])
        agent = _make_agent(llm)
        gen = agent.stream("Hello", "ctx-close-test")
        first = await gen.__anext__()  # consume initial "Analyzing..." event
        self.assertEqual(first["status"], "working")
        await gen.aclose()  # simulate caller closing mid-stream


if __name__ == "__main__":
    unittest.main()
