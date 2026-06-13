from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

REPO_ROOT = Path(__file__).resolve().parent
APP_ROOT = REPO_ROOT / "app"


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


def _make_supervisor(supervisor_llm, dispatch_backend):
    from app.supervisor.agent import SupervisorAgent
    from app.core.skill_loader import RuntimeSkillLoader

    loader = RuntimeSkillLoader()
    loader.load_skill_roots(
        [
            ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
            ("shared", APP_ROOT / "common" / "skills"),
        ]
    )
    return SupervisorAgent(
        llm=supervisor_llm,
        skill_loader=loader,
        dispatch_backend=dispatch_backend,
    )


class ProposalDispatchIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_supervisor_accepts_injected_dispatch_backend(self) -> None:
        """Supervisor must accept a custom dispatch_backend without raising."""
        from app.supervisor.dispatch_contract import InProcessDispatchBackend

        mock_run = AsyncMock(return_value="Hedging proposal result.")
        backend = InProcessDispatchBackend(routes={"proposal": mock_run})
        supervisor_llm = _make_mock_llm(["Here is the proposal."])

        agent = _make_supervisor(supervisor_llm, backend)
        response_text, status = await agent._invoke_async(
            "Give me a hedging proposal for EUR/USD", "ctx-integ-001"
        )

        self.assertIsInstance(response_text, str)

    async def test_dispatch_backend_proposal_agent_run_is_callable(self) -> None:
        """ProposalAgent.run must be callable as an async function."""
        from app.proposal.agent import ProposalAgent

        proposal_llm = _make_mock_llm(["EUR/USD hedge: FX Forward at 0.80 ratio."])
        proposal_agent = ProposalAgent(llm=proposal_llm)

        result = await proposal_agent.run("Hedge our EUR/USD exposure", "ctx-integ-002")

        self.assertIsInstance(result, str)
        self.assertIn("FX Forward", result)

    async def test_inprocess_backend_routes_to_proposal_agent(self) -> None:
        """InProcessDispatchBackend with ProposalAgent.run must return agent response."""
        from app.common.types import DispatchPlan
        from app.proposal.agent import ProposalAgent
        from app.supervisor.dispatch_contract import InProcessDispatchBackend

        proposal_llm = _make_mock_llm(["Proposal: hedge 80% of EUR/USD exposure."])
        proposal_agent = ProposalAgent(llm=proposal_llm)
        backend = InProcessDispatchBackend(routes={"proposal": proposal_agent.run})

        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="Hedging request",
            normalized_user_request="Hedge EUR/USD",
            context_id="ctx-integ-003",
        )
        result = await backend.prepare(plan)

        self.assertIn("EUR/USD", result)

    async def test_supervisor_with_noop_backend_still_works(self) -> None:
        """Supervisor with NoopDispatchBackend must still return a string response."""
        from app.supervisor.dispatch_contract import NoopDispatchBackend

        supervisor_llm = _make_mock_llm(["I will handle this request directly."])
        agent = _make_supervisor(supervisor_llm, NoopDispatchBackend())

        response_text, status = await agent._invoke_async(
            "What is the current EUR/USD rate?", "ctx-integ-004"
        )

        self.assertIsInstance(response_text, str)
        self.assertGreater(len(response_text), 0)

    async def test_proposal_agent_run_returns_str_for_any_request(self) -> None:
        """ProposalAgent.run must return a non-empty string for any request."""
        from app.proposal.agent import ProposalAgent

        proposal_llm = _make_mock_llm(
            ["No live data available, but here's the approach."]
        )
        proposal_agent = ProposalAgent(llm=proposal_llm)

        result = await proposal_agent.run(
            "Give me a hedging recommendation", "ctx-integ-005"
        )

        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

    async def test_dispatch_with_json_input(self) -> None:
        """ProposalAgent.run must accept JSON-formatted input string."""
        import json

        from app.proposal.agent import ProposalAgent

        proposal_llm = _make_mock_llm(['{"status":"success","message":"Done"}'])
        proposal_agent = ProposalAgent(llm=proposal_llm)

        raw = json.dumps({"userQuery": "Increase loan amount by 500000"})
        result = await proposal_agent.run(raw, "ctx-integ-json-001")

        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

    async def test_dispatch_proposal_agent_has_tools(self) -> None:
        """ProposalAgent created for dispatch must have tools bound."""
        from app.proposal.agent import ProposalAgent

        proposal_llm = _make_mock_llm(["Response."])
        proposal_agent = ProposalAgent(llm=proposal_llm)

        self.assertTrue(hasattr(proposal_agent, "tools"))
        self.assertGreater(len(proposal_agent.tools), 0)
        tool_names = [t.name for t in proposal_agent.tools]
        self.assertIn("load_skill_body", tool_names)
        self.assertIn("load_skill_reference", tool_names)

    async def test_supervisor_default_backend_creates_tooled_agent(self) -> None:
        """Default dispatch backend builds a ProposalAgent with tools."""
        from app.supervisor.agent import _build_default_dispatch_backend
        from app.supervisor.dispatch_contract import InProcessDispatchBackend

        backend = _build_default_dispatch_backend()
        self.assertIsInstance(backend, InProcessDispatchBackend)

    async def test_supervisor_default_backend_registers_change_agent(self) -> None:
        from app.supervisor.agent import _build_default_dispatch_backend

        backend = _build_default_dispatch_backend()
        self.assertIn("changer", backend._routes)


if __name__ == "__main__":
    unittest.main()
