from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_mock_llm(response: str = "ok"):
    from langchain_core.messages import AIMessage

    async def ainvoke(messages, **kwargs):
        return AIMessage(content=response)

    mock = MagicMock()
    mock.ainvoke = ainvoke
    mock.bind_tools = MagicMock(return_value=mock)
    return mock


class ProposalAgentSpanErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_records_business_attrs_when_ainvoke_raises(self) -> None:
        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent(llm=_make_mock_llm())
        agent.graph.ainvoke = AsyncMock(side_effect=RuntimeError("boom"))
        prior_state = MagicMock()
        prior_state.values = {"messages": []}
        agent.graph.aget_state = AsyncMock(return_value=prior_state)

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch("app.core.observability.invoke_agent_span", return_value=fake_cm):
            with self.assertRaises(RuntimeError):
                await agent.run("hello", "ctx-fail")

        attrs: dict[str, str] = {}
        for c in fake_span.set_attribute.call_args_list:
            if len(c.args) == 2:
                attrs[c.args[0]] = c.args[1]
        self.assertEqual(attrs.get("agent.name"), "proposal")
        self.assertEqual(attrs.get("response.length"), "0")
        self.assertIn("agent.call_count", attrs)
        self.assertIn("tool.call_count", attrs)


if __name__ == "__main__":
    unittest.main()
