from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.proposal.types import ProposalResponse

REPO_ROOT = Path(__file__).resolve().parents[2]


async def _empty_aget_state(config=None):
    state = MagicMock()
    state.values = {"messages": []}
    return state


def _make_structured_mock_llm(structured_responses: list[ProposalResponse]):
    """Return a mock graph that simulates create_agent with structured_response."""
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
    mock_graph.aget_state = _empty_aget_state
    return mock_graph


class StructuredOutputTests(unittest.IsolatedAsyncioTestCase):
    async def _make_agent_with_graph(
        self, structured_responses: list[ProposalResponse]
    ) -> object:
        from app.proposal.backend import StubProposalBackend
        from app.proposal.agent import ProposalAgent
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
        agent.graph = _make_structured_mock_llm(structured_responses)
        return agent

    async def test_run_returns_valid_proposal_response_json(self) -> None:
        expected = ProposalResponse(
            status="awaiting_input",
            message="Please provide company_code.",
            proposalCase="amount_increase",
        )
        agent = await self._make_agent_with_graph([expected])

        raw = await agent.run("increase amount", "ctx-struct-001")
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "awaiting_input")
        self.assertIn("company_code", parsed.message)

    async def test_run_success_with_deals_returns_structured_json(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
        )

        deal = ProposalDealAmountIncrease(
            item=1,
            companyCode="1000",
            companyCodeName="Test Corp",
            financialTransactionNumber="FT-001",
            counterparty="CP-001",
            counterpartyName="Bank A",
            startTerm="2026-01-01",
            endTerm="2026-12-31",
            percentageRate="3.50",
            interestMarkupMarkdownValue="",
            interestReference="",
            estimatedInterestRate="3.50",
            interestCategory="02",
            interestCategoryName="Fixed Rate",
            amountInTransactionCurrency="500000.00",
            nominalAmountCurrency="EUR",
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[deal],
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        expected = ProposalResponse(
            status="success",
            message="Found 1 deal",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        agent = await self._make_agent_with_graph([expected])

        raw = await agent.run("increase EUR loan for 1000", "ctx-struct-002")
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "success")
        self.assertIsNotNone(parsed.proposalDetail)
        self.assertEqual(len(parsed.proposalDetail.amountIncreaseDeals), 1)
        self.assertEqual(
            parsed.proposalDetail.amountIncreaseDeals[0].companyCode, "1000"
        )

    async def test_run_success_no_detail_returns_structured_json(self) -> None:
        expected = ProposalResponse(
            status="success",
            message="No instruments matched.",
            proposalCase="amount_increase",
        )
        agent = await self._make_agent_with_graph([expected])

        raw = await agent.run("increase loan", "ctx-struct-003")
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "success")
        self.assertIsNone(parsed.proposalDetail)

    async def test_run_multiturn_awaiting_then_success(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
        )

        awaiting = ProposalResponse(
            status="awaiting_input",
            message="Need company_code.",
            proposalCase="amount_increase",
        )
        deal = ProposalDealAmountIncrease(
            item=1,
            companyCode="0001",
            companyCodeName="Test Corp",
            financialTransactionNumber="FT-100",
            counterparty="CP-001",
            counterpartyName="Bank A",
            startTerm="2026-01-01",
            endTerm="2026-12-31",
            percentageRate="3.50",
            interestMarkupMarkdownValue="",
            interestReference="",
            estimatedInterestRate="3.50",
            interestCategory="02",
            interestCategoryName="Fixed Rate",
            amountInTransactionCurrency="100000.00",
            nominalAmountCurrency="EUR",
            increaseAmount="100000.00",
            paymentDate="2026-03-01",
        )
        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[deal],
            increaseAmount="100000.00",
            paymentDate="2026-03-01",
        )
        success = ProposalResponse(
            status="success",
            message="Proposal ready",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        agent = await self._make_agent_with_graph([awaiting, success])

        raw1 = await agent.run("increase amount", "ctx-struct-004")
        parsed1 = ProposalResponse.model_validate_json(raw1)
        self.assertEqual(parsed1.status, "awaiting_input")

        raw2 = await agent.run("company code 0001", "ctx-struct-004")
        parsed2 = ProposalResponse.model_validate_json(raw2)
        self.assertEqual(parsed2.status, "success")
        self.assertIsNotNone(parsed2.proposalDetail)
        self.assertEqual(len(parsed2.proposalDetail.amountIncreaseDeals), 1)


class StructuredResponseKeyTests(unittest.IsolatedAsyncioTestCase):
    """Verify run() reads structured_response, not messages[-1].content."""

    async def test_run_prefers_structured_response_over_message_content(self) -> None:
        from langchain_core.messages import AIMessage
        from app.proposal.backend import StubProposalBackend
        from app.proposal.agent import ProposalAgent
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

        structured = ProposalResponse(
            status="success",
            message="Structured path used",
            proposalCase="amount_increase",
        )

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": [AIMessage(content="wrong free-text content")],
                "structured_response": structured,
            }

        mock_graph = MagicMock()
        mock_graph.ainvoke = fake_ainvoke
        mock_graph.aget_state = _empty_aget_state
        agent.graph = mock_graph

        raw = await agent.run("test", "ctx-key-001")
        parsed = ProposalResponse.model_validate_json(raw)
        self.assertEqual(parsed.message, "Structured path used")


class HybridStructuredOutputTests(unittest.IsolatedAsyncioTestCase):
    """Verify the hybrid approach: structured output for status, builder for success+deals."""

    async def _make_agent(self) -> object:
        from app.proposal.backend import StubProposalBackend
        from app.proposal.agent import ProposalAgent
        from app.core.skill_loader import RuntimeSkillLoader

        app_dir = REPO_ROOT / "app"
        loader = RuntimeSkillLoader()
        loader.load_skill_roots([("proposal_local", app_dir / "proposal" / "skills")])

        mock_llm = MagicMock()
        mock_llm.bind_tools = MagicMock(return_value=mock_llm)

        return ProposalAgent(
            llm=mock_llm,
            skill_loader=loader,
            backend=StubProposalBackend(),
        )

    async def test_structured_awaiting_input_returns_correct_status(self) -> None:
        """When LLM returns structured awaiting_input, status must NOT be error."""
        from langchain_core.messages import AIMessage

        structured = ProposalResponse(
            status="awaiting_input",
            proposalCase="amount_increase",
            message="Please provide currency code, payment date, and increase amount.",
        )
        agent = await self._make_agent()

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": [AIMessage(content=structured.model_dump_json())],
                "structured_response": structured,
            }

        agent.graph = MagicMock()
        agent.graph.ainvoke = fake_ainvoke
        agent.graph.aget_state = _empty_aget_state

        raw = await agent.run(
            "increase amount for company 1010 product 55I", "ctx-hybrid-001"
        )
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "awaiting_input")
        self.assertEqual(parsed.proposalCase, "amount_increase")
        self.assertIn("currency", parsed.message.lower())

    async def test_structured_error_passes_through(self) -> None:
        """When LLM returns structured error, it passes through unchanged."""
        from langchain_core.messages import AIMessage

        structured = ProposalResponse(
            status="error",
            proposalCase="out_of_scope",
            message="This request is outside my capabilities.",
        )
        agent = await self._make_agent()

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": [AIMessage(content=structured.model_dump_json())],
                "structured_response": structured,
            }

        agent.graph = MagicMock()
        agent.graph.ainvoke = fake_ainvoke
        agent.graph.aget_state = _empty_aget_state

        raw = await agent.run("what is the weather", "ctx-hybrid-002")
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "error")
        self.assertEqual(parsed.proposalCase, "out_of_scope")

    async def test_structured_success_with_deals_overrides_detail_from_builder(
        self,
    ) -> None:
        """When LLM returns success AND the MCP list tool was called,
        proposalDetail must come from the response builder (tool results), not the LLM."""
        import json

        from langchain_core.messages import AIMessage, ToolMessage

        odata_envelope = json.dumps(
            {
                "d": {
                    "results": [
                        {
                            "CompanyCode": "1010",
                            "CompanyCodeName": "Test Corp",
                            "FinancialTransaction": "FT-999",
                            "Counterparty": "CP-01",
                            "BusinessPartnerName": "Bank A",
                            "TermStartDate": "2026-01-01",
                            "TermEndDate": "2026-12-31",
                            "ConditionPercentageRate": "3.50",
                            "InterestMarkupMarkdownValue": "",
                            "InterestReference": "",
                            "FinTransEstimatedInterestRate": "3.50",
                            "FinConditionInterestCategory": "02",
                            "FinCndnInterestCategoryName": "Fixed Rate",
                            "AmountInTransactionCurrency": "1000000.00",
                            "FinTransFlowNomAmtCrcy": "EUR",
                        }
                    ],
                    "__count": "1",
                }
            }
        )

        structured_from_llm = ProposalResponse(
            status="success",
            proposalCase="amount_increase",
            message="Found 1 deal for your request.",
        )

        tool_msg = ToolMessage(
            content=odata_envelope,
            name="mcp_TreaFinMCP_V2_list_Financial_Transaction",
            tool_call_id="call_123",
        )
        ai_msg = AIMessage(content=structured_from_llm.model_dump_json())

        agent = await self._make_agent()

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": [tool_msg, ai_msg],
                "structured_response": structured_from_llm,
            }

        agent.graph = MagicMock()
        agent.graph.ainvoke = fake_ainvoke
        agent.graph.aget_state = _empty_aget_state

        raw = await agent.run(
            "increase amount 500000.00 payment date 2026-06-01 for company 1010",
            "ctx-hybrid-003",
        )
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "success")
        self.assertEqual(parsed.proposalCase, "amount_increase")
        self.assertIsNotNone(parsed.proposalDetail)
        self.assertEqual(
            parsed.proposalDetail.amountIncreaseDeals[0].financialTransactionNumber,
            "FT-999",
        )
        self.assertEqual(
            parsed.proposalDetail.amountIncreaseDeals[0].increaseAmount, "500000.00"
        )

    async def test_structured_success_without_deals_returns_llm_response(self) -> None:
        """When LLM returns success but fetch_deals was NOT called,
        return the LLM's structured response as-is."""
        from langchain_core.messages import AIMessage

        structured = ProposalResponse(
            status="success",
            proposalCase="amount_increase",
            message="No instruments matched your criteria.",
        )
        agent = await self._make_agent()

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": [AIMessage(content=structured.model_dump_json())],
                "structured_response": structured,
            }

        agent.graph = MagicMock()
        agent.graph.ainvoke = fake_ainvoke
        agent.graph.aget_state = _empty_aget_state

        raw = await agent.run("increase loan", "ctx-hybrid-004")
        parsed = ProposalResponse.model_validate_json(raw)

        self.assertEqual(parsed.status, "success")
        self.assertIsNone(parsed.proposalDetail)


class StaleHistoryTests(unittest.IsolatedAsyncioTestCase):
    """Verify that stale fetch_deals from prior turns do not override current-turn results."""

    async def _make_agent(self) -> object:
        from app.proposal.backend import StubProposalBackend
        from app.proposal.agent import ProposalAgent
        from app.core.skill_loader import RuntimeSkillLoader

        app_dir = REPO_ROOT / "app"
        loader = RuntimeSkillLoader()
        loader.load_skill_roots([("proposal_local", app_dir / "proposal" / "skills")])

        mock_llm = MagicMock()
        mock_llm.bind_tools = MagicMock(return_value=mock_llm)

        return ProposalAgent(
            llm=mock_llm,
            skill_loader=loader,
            backend=StubProposalBackend(),
        )

    async def test_stale_fetch_deals_in_history_does_not_override_current_turn(
        self,
    ) -> None:
        """When prior turn has an MCP list call but current turn only has
        fetch_instrument_details, the response builder must NOT rebuild
        from the stale prior-turn data."""
        import json

        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

        stale_envelope = json.dumps(
            {
                "d": {
                    "results": [
                        {
                            "CompanyCode": "1010",
                            "CompanyCodeName": "Test Corp",
                            "FinancialTransaction": "STALE-001",
                            "Counterparty": "CP-01",
                            "BusinessPartnerName": "Bank A",
                            "TermStartDate": "2026-01-01",
                            "TermEndDate": "2026-12-31",
                            "ConditionPercentageRate": "3.50",
                            "AmountInTransactionCurrency": "1000000.00",
                            "FinTransFlowNomAmtCrcy": "EUR",
                        }
                    ],
                    "__count": "1",
                }
            }
        )

        prior_turn_messages = [
            HumanMessage(content="get proposals for company 1010"),
            ToolMessage(
                content=stale_envelope,
                name="mcp_TreaFinMCP_V2_list_Financial_Transaction",
                tool_call_id="call_old",
            ),
            AIMessage(content="Here are the proposals."),
        ]

        structured_current = ProposalResponse(
            status="success",
            proposalCase="amount_increase",
            message="Details for transaction 1000000000762.",
        )
        current_turn_messages = [
            HumanMessage(content="show details of 1000000000762"),
            ToolMessage(
                content='[{"company_code":"1010","transaction_number":"1000000000762"}]',
                name="fetch_instrument_details",
                tool_call_id="call_new",
            ),
            AIMessage(content=structured_current.model_dump_json()),
        ]

        all_messages = prior_turn_messages + current_turn_messages
        prior_count = len(prior_turn_messages)

        agent = await self._make_agent()

        async def fake_aget_state(config=None):
            state = MagicMock()
            state.values = {"messages": prior_turn_messages}
            return state

        async def fake_ainvoke(input_dict, config=None, **kwargs):
            return {
                "messages": all_messages,
                "structured_response": structured_current,
            }

        agent.graph = MagicMock()
        agent.graph.aget_state = fake_aget_state
        agent.graph.ainvoke = fake_ainvoke

        raw = await agent.run("show details of 1000000000762", "ctx-stale-001")
        parsed = ProposalResponse.model_validate_json(raw)

        assert parsed.status == "success"
        assert parsed.message == "Details for transaction 1000000000762."
        assert parsed.proposalDetail is None


class SkillMdSchemaAlignmentTests(unittest.TestCase):
    """C1: SKILL.md output format must match ProposalResponse schema."""

    def setUp(self) -> None:
        self.skill_md = (
            REPO_ROOT
            / "app"
            / "proposal"
            / "skills"
            / "propose-amount-increase"
            / "SKILL.md"
        ).read_text(encoding="utf-8")

    def test_skill_md_uses_proposalDetail_not_flat_proposal(self) -> None:
        self.assertIn("proposalDetail", self.skill_md)
        self.assertNotIn('"proposal":', self.skill_md)

    def test_skill_md_uses_amountIncreaseDeals(self) -> None:
        self.assertIn("amountIncreaseDeals", self.skill_md)

    def test_skill_md_states_unified_list(self) -> None:
        self.assertIn("single unified list", self.skill_md)

    def test_skill_md_uses_item_not_priority(self) -> None:
        self.assertNotIn('"priority"', self.skill_md)
        self.assertIn('"item"', self.skill_md)

    def test_skill_md_nests_increaseAmount_inside_proposalDetail(self) -> None:
        self.assertIn('"increaseAmount"', self.skill_md)
        self.assertNotIn(
            '"increaseAmount": "500000.00"\n}',
            self.skill_md,
        )


if __name__ == "__main__":
    unittest.main()
