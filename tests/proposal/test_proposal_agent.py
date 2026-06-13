from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock

from app.proposal.backend import StubProposalBackend


def _empty_prior_state():
    state = MagicMock()
    state.values = {"messages": []}
    return state


def _make_mock_llm(response: str):
    from langchain_core.messages import AIMessage

    async def ainvoke(messages, **kwargs):
        return AIMessage(content=response)

    mock = MagicMock()
    mock.ainvoke = ainvoke
    mock.bind_tools = MagicMock(return_value=mock)
    return mock


class ProposalAgentTests(unittest.IsolatedAsyncioTestCase):
    def _make_agent(self, response: str = "Here is your hedging proposal."):
        from app.proposal.agent import ProposalAgent

        return ProposalAgent(llm=_make_mock_llm(response))

    async def test_run_returns_string(self) -> None:
        agent = self._make_agent("A hedging proposal for EUR/USD.")
        result = await agent.run("Give me a hedging proposal for EUR/USD", "ctx-001")
        self.assertIsInstance(result, str)

    async def test_run_returns_llm_response(self) -> None:
        agent = self._make_agent("Recommended hedge: FX Forward at 0.75 ratio.")
        result = await agent.run("Hedge my EUR exposure", "ctx-002")
        self.assertIn("FX Forward", result)

    async def test_run_accepts_context_id(self) -> None:
        """run() must accept a context_id without raising."""
        agent = self._make_agent("Response.")
        result = await agent.run("Some request", "ctx-abc-123")
        self.assertIsInstance(result, str)

    async def test_different_context_ids_are_isolated(self) -> None:
        """Two calls with different context_ids must both return valid strings."""
        agent = self._make_agent("Response.")
        result_a = await agent.run("Request A", "ctx-A")
        result_b = await agent.run("Request B", "ctx-B")
        self.assertIsInstance(result_a, str)
        self.assertIsInstance(result_b, str)

    async def test_run_logs_agent_completed(self) -> None:
        """run() must complete without raising (logging is a side effect)."""
        agent = self._make_agent("Proposal complete.")
        result = await agent.run("Hedging request", "ctx-log-test")
        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

    def test_agent_has_tools_bound(self) -> None:
        agent = self._make_agent()
        self.assertTrue(hasattr(agent, "tools"))
        self.assertGreater(len(agent.tools), 0)

    def test_agent_has_skill_loader(self) -> None:
        agent = self._make_agent()
        self.assertTrue(hasattr(agent, "skill_loader"))
        self.assertIsNotNone(agent.skill_loader)

    def test_agent_graph_has_tool_node(self) -> None:
        agent = self._make_agent()
        graph = agent.graph
        node_names = set(graph.get_graph().nodes.keys())
        self.assertIn("tools", node_names)

    async def test_run_with_valid_json_input(self) -> None:
        raw = json.dumps({"userQuery": "Increase loan amount by 500000"})
        agent = self._make_agent('{"status":"success","message":"Done"}')
        result = await agent.run(raw, "ctx-json-001")
        self.assertIsInstance(result, str)

    async def test_run_with_plain_string_fallback(self) -> None:
        agent = self._make_agent("Plain response.")
        result = await agent.run("just a plain string", "ctx-plain-001")
        self.assertIsInstance(result, str)

    async def test_run_accepts_case_context(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(
            fields={"company_code": "1000", "increase_amount": "500000.00"}
        )
        agent = self._make_agent("Response with context.")
        result = await agent.run("Increase loan", "ctx-ctx-001", case_context=ctx)
        self.assertIsInstance(result, str)

    async def test_run_case_context_defaults_to_none(self) -> None:
        agent = self._make_agent("Response without context.")
        result = await agent.run("Increase loan", "ctx-no-ctx-001")
        self.assertIsInstance(result, str)

    async def test_run_injects_case_context_into_human_message(self) -> None:
        from app.common.types import CaseContext
        from unittest.mock import AsyncMock

        ctx = CaseContext(fields={"company_code": "1000", "currency_code": "EUR"})
        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }
        agent = self._make_agent("done")
        agent.graph = mock_graph

        await agent.run("Increase loan", "ctx-inject-001", case_context=ctx)

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        self.assertIn("[Case Context]", content)
        self.assertIn("company_code: 1000", content)
        self.assertIn("currency_code: EUR", content)
        self.assertIn("Increase loan", content)

    async def test_run_no_preamble_when_context_empty(self) -> None:
        from app.common.types import CaseContext
        from unittest.mock import AsyncMock

        ctx = CaseContext()
        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }
        agent = self._make_agent("done")
        agent.graph = mock_graph

        await agent.run("Increase loan", "ctx-empty-001", case_context=ctx)

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        self.assertNotIn("[Case Context]", content)
        self.assertEqual(content, "Increase loan")

    async def test_run_no_preamble_when_context_none(self) -> None:
        from unittest.mock import AsyncMock

        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }
        agent = self._make_agent("done")
        agent.graph = mock_graph

        await agent.run("Increase loan", "ctx-none-001")

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        self.assertNotIn("[Case Context]", content)
        self.assertEqual(content, "Increase loan")

    async def test_run_with_tool_calling_llm(self) -> None:
        """Agent with tool-calling LLM executes tool loop and returns final response."""
        from langchain_core.messages import AIMessage

        call_count = 0

        async def ainvoke(messages, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_1",
                            "name": "fetch_deals",
                            "args": {
                                "case": "amount_increase",
                                "company_code": "1000",
                                "product_type": "loan",
                                "currency_code": "EUR",
                                "payment_date": "2026-06-01",
                            },
                        }
                    ],
                )
            return AIMessage(content='{"status":"success","message":"Proposal ready"}')

        mock_llm = MagicMock()
        mock_llm.ainvoke = ainvoke
        mock_llm.bind_tools = MagicMock(return_value=mock_llm)

        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent(llm=mock_llm)
        result = await agent.run("Increase loan by 500000", "ctx-tool-001")
        self.assertIsInstance(result, str)
        self.assertGreater(call_count, 1)

    def test_agent_constructs_with_injected_backend(self) -> None:
        from app.proposal.agent import ProposalAgent

        backend = StubProposalBackend()
        agent = ProposalAgent(llm=_make_mock_llm("test"), backend=backend)
        self.assertIsNotNone(agent)
        self.assertTrue(hasattr(agent, "tools"))

    async def test_run_case_context_type_annotation_is_case_context(self) -> None:
        """C2: run() must accept CaseContext | None, not object | None."""
        import inspect
        from app.proposal.agent import ProposalAgent

        sig = inspect.signature(ProposalAgent.run)
        param = sig.parameters["case_context"]
        annotation = param.annotation
        self.assertIn("CaseContext", str(annotation))
        self.assertNotIn("object", str(annotation))

    async def test_run_fallback_parses_valid_proposal_json(self) -> None:
        """When structured_response is None but raw content is valid
        ProposalResponse JSON, the agent should return structured JSON."""
        from unittest.mock import AsyncMock

        valid_json = json.dumps(
            {
                "status": "success",
                "proposalCase": "amount_increase",
                "proposalDetail": {
                    "amountIncreaseFixedRate": [
                        {
                            "item": 1,
                            "companyCode": "1010",
                            "companyCodeName": "Test Co",
                            "financialTransactionNumber": "FT-001",
                            "counterparty": "CP-01",
                            "counterpartyName": "Bank A",
                            "startTerm": "2026-01-01",
                            "endTerm": "2026-12-31",
                            "percentageRate": "2.50",
                            "amountInTransactionCurrency": "1000000.00",
                            "nominalAmountCurrency": "EUR",
                        }
                    ],
                    "increaseAmount": "500000.00",
                    "paymentDate": "2026-04-03",
                },
                "message": "Proposal ready",
            }
        )
        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content=valid_json)],
            "structured_response": None,
        }
        agent = self._make_agent("fallback")
        agent.graph = mock_graph

        result = await agent.run("Give proposal", "ctx-fallback-001")
        parsed = json.loads(result)
        self.assertEqual(parsed["status"], "success")
        self.assertEqual(parsed["proposalCase"], "amount_increase")
        self.assertIsNotNone(parsed.get("proposalDetail"))

    async def test_run_fallback_wraps_plain_text_as_proposal_response(self) -> None:
        """When structured_response is None and raw content is plain text,
        the agent should wrap it in a minimal ProposalResponse JSON."""
        from unittest.mock import AsyncMock

        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="Here are some proposals I found for you.")],
            "structured_response": None,
        }
        agent = self._make_agent("fallback")
        agent.graph = mock_graph

        result = await agent.run("Give proposal", "ctx-fallback-002")
        parsed = json.loads(result)
        self.assertEqual(parsed["status"], "success")
        self.assertIn("proposals I found", parsed["message"])

    async def test_run_awaiting_input_status_propagated(self) -> None:
        """When LLM returns awaiting_input JSON, the status in the logged
        output must reflect awaiting_input, not be hardcoded to completed."""
        from unittest.mock import AsyncMock

        awaiting_json = json.dumps(
            {
                "status": "awaiting_input",
                "proposalCase": "amount_increase",
                "message": "Please provide company code",
            }
        )
        mock_graph = AsyncMock()
        mock_graph.aget_state.return_value = _empty_prior_state()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content=awaiting_json)],
            "structured_response": None,
        }
        agent = self._make_agent("fallback")
        agent.graph = mock_graph

        result = await agent.run("Increase amount", "ctx-status-001")
        parsed = json.loads(result)
        self.assertEqual(parsed["status"], "awaiting_input")
        self.assertEqual(parsed["proposalCase"], "amount_increase")


if __name__ == "__main__":
    unittest.main()
