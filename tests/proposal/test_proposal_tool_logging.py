from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock


class ProposalAgentToolLoggingTests(unittest.IsolatedAsyncioTestCase):
    """Proposal agent must log which tools were invoked after graph execution."""

    def _make_agent(self) -> object:
        from app.proposal.agent import ProposalAgent
        from app.proposal.backend import StubProposalBackend

        mock_llm = MagicMock()
        return ProposalAgent(
            llm=mock_llm,
            backend=StubProposalBackend(),
        )

    async def test_logs_tools_used_after_invoke(self) -> None:
        agent = self._make_agent()

        from langchain_core.messages import ToolMessage

        tool_msg = ToolMessage(name="fetch_deals", content="[]", tool_call_id="tc-1")

        final_msg = MagicMock()
        final_msg.content = '{"status": "success"}'
        final_msg.tool_calls = []

        mock_result = {
            "messages": [tool_msg, final_msg],
            "structured_response": None,
        }
        agent.graph.ainvoke = AsyncMock(return_value=mock_result)

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("test request", "ctx-tool-log")

        tools_used_records = [r for r in cm.records if r.message == "agent.tools_used"]
        self.assertTrue(len(tools_used_records) > 0)
        self.assertEqual(
            getattr(tools_used_records[0], "tools_invoked", None),
            ["fetch_deals"],
        )

    async def test_logs_empty_tools_when_no_tool_messages(self) -> None:
        agent = self._make_agent()

        final_msg = MagicMock()
        final_msg.content = '{"status": "success"}'
        final_msg.tool_calls = []

        mock_result = {
            "messages": [final_msg],
            "structured_response": None,
        }
        agent.graph.ainvoke = AsyncMock(return_value=mock_result)

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("test request", "ctx-no-tools")

        tools_used_records = [r for r in cm.records if r.message == "agent.tools_used"]
        self.assertTrue(len(tools_used_records) > 0)
        self.assertEqual(
            getattr(tools_used_records[0], "tools_invoked", None),
            [],
        )

    async def test_logs_multiple_tools_in_order(self) -> None:
        agent = self._make_agent()

        from langchain_core.messages import ToolMessage

        tool_msg_1 = ToolMessage(
            name="load_skill_body", content="skill body", tool_call_id="tc-1"
        )

        tool_msg_2 = ToolMessage(name="fetch_deals", content="[]", tool_call_id="tc-2")

        final_msg = MagicMock()
        final_msg.content = '{"status": "success"}'
        final_msg.tool_calls = []

        mock_result = {
            "messages": [tool_msg_1, tool_msg_2, final_msg],
            "structured_response": None,
        }
        agent.graph.ainvoke = AsyncMock(return_value=mock_result)

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("test request", "ctx-multi-tools")

        tools_used_records = [r for r in cm.records if r.message == "agent.tools_used"]
        self.assertTrue(len(tools_used_records) > 0)
        self.assertEqual(
            getattr(tools_used_records[0], "tools_invoked", None),
            ["load_skill_body", "fetch_deals"],
        )


if __name__ == "__main__":
    unittest.main()
