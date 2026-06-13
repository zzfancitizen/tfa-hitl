from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.proposal.types import ProposalResponse

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_structured_mock_graph(structured_responses: list[ProposalResponse]):
    from langchain_core.messages import AIMessage

    call_count = 0

    async def ainvoke(input_dict, config=None, **kwargs):
        nonlocal call_count
        resp = structured_responses[call_count % len(structured_responses)]
        call_count += 1
        return {
            "messages": [AIMessage(content=resp.model_dump_json())],
            "structured_response": resp,
        }

    mock_graph = MagicMock()
    mock_graph.ainvoke = ainvoke

    async def aget_state(config=None):
        state = MagicMock()
        state.values = {"messages": []}
        return state

    mock_graph.aget_state = aget_state
    return mock_graph


async def _make_proposal_agent(structured_responses: list[ProposalResponse]):
    from app.proposal.agent import ProposalAgent
    from app.proposal.backend import StubProposalBackend
    from app.core.skill_loader import RuntimeSkillLoader

    app_dir = REPO_ROOT / "app"
    loader = RuntimeSkillLoader()
    loader.load_skill_roots([("proposal_local", app_dir / "proposal" / "skills")])

    mock_llm = MagicMock()
    mock_llm.bind_tools = MagicMock(return_value=mock_llm)

    agent = ProposalAgent(
        llm=mock_llm,
        skill_loader=loader,
        backend=StubProposalBackend(),
    )
    agent.graph = _make_structured_mock_graph(structured_responses)
    return agent


class ProposalRunStatusLoggingTests(unittest.IsolatedAsyncioTestCase):
    """Verify run() logs agent.finished with the correct status field."""

    async def test_logs_awaiting_input_status(self) -> None:
        expected = ProposalResponse(
            status="awaiting_input",
            message="Need company_code.",
            proposalCase="amount_increase",
        )
        agent = await _make_proposal_agent([expected])

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("increase amount", "ctx-plog-await")

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "awaiting_input")
        self.assertEqual(finished_logs[0].agent_name, "proposal")

    async def test_logs_success_status(self) -> None:
        expected = ProposalResponse(
            status="success",
            message="Proposal ready.",
            proposalCase="amount_increase",
        )
        agent = await _make_proposal_agent([expected])

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("increase loan", "ctx-plog-done")

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "success")

    async def test_logs_followup_status(self) -> None:
        expected = ProposalResponse(
            status="followup",
            message="Cancelled.",
            proposalCase="amount_increase",
        )
        agent = await _make_proposal_agent([expected])

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("cancel", "ctx-plog-followup")

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "followup")

    async def test_no_agent_completed_log_exists(self) -> None:
        expected = ProposalResponse(
            status="success",
            message="Done.",
            proposalCase="amount_increase",
        )
        agent = await _make_proposal_agent([expected])

        with self.assertLogs("app.proposal.agent", level="INFO") as cm:
            await agent.run("test", "ctx-plog-none")

        completed_logs = [r for r in cm.records if r.message == "agent.completed"]
        self.assertEqual(len(completed_logs), 0)


if __name__ == "__main__":
    unittest.main()
