from __future__ import annotations

import json
import unittest

from app.proposal.types import ProposalResponse


def _make_structured(
    message: str = "",
    status: str = "success",
    proposal_case: str = "amount_increase",
    ui_intent: str = "show_proposals",
) -> ProposalResponse:
    return ProposalResponse(
        status=status,
        proposalCase=proposal_case,
        message=message,
        ui_intent=ui_intent,
    )


def _sample_deal(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "item": 1,
        "companyCode": "1010",
        "companyCodeName": "Company Code 1010",
        "financialTransactionNumber": "1000000000264",
        "counterparty": "10537001",
        "counterpartyName": "Deutsche Bank",
        "startTerm": "2026-01-29",
        "endTerm": "2026-04-29",
        "percentageRate": "1.0000000",
        "interestMarkupMarkdownValue": "",
        "interestReference": "",
        "estimatedInterestRate": "1.0",
        "interestCategory": "02",
        "interestCategoryName": "Fixed Rate",
        "amountInTransactionCurrency": "100000.00",
        "nominalAmountCurrency": "EUR",
    }
    return {**base, **overrides}


def _fake_tool_message(name: str, content: str) -> object:
    from langchain_core.messages import ToolMessage

    return ToolMessage(name=name, content=content, tool_call_id=f"tc-{name}")


class ExtractFetchDealsResultTests(unittest.TestCase):
    """Replaces extraction tests after migration to first-class MCP tools.

    The extractor now reads OData JSON ``d.results`` from any MCP list-tool
    invocation named ``mcp_TreaFinMCP_V2_list_Financial_Transaction``
    and returns a flat list of business-renamed deals. Case wrapping is the
    caller's job (decided from ``ProposalResponse.proposalCase``).
    """

    _LIST_TOOL = "mcp_TreaFinMCP_V2_list_Financial_Transaction"

    def _odata_envelope(self, results: list[dict[str, object]]) -> str:
        return json.dumps({"d": {"results": results, "__count": str(len(results))}})

    def test_extracts_deals_and_renames_fields_from_mcp_response(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        envelope = self._odata_envelope(
            [
                {
                    "CompanyCode": "1010",
                    "FinancialTransaction": "1000000000264",
                    "Counterparty": "10537001",
                    "FinTransEstimatedInterestRate": "1.0",
                    "TermStartDate": "/Date(1735776000000)/",
                    "TermEndDate": "/Date(1743206400000)/",
                }
            ]
        )
        messages = [
            _fake_tool_message("load_skill_body", "some skill"),
            _fake_tool_message(self._LIST_TOOL, envelope),
        ]
        deals = _extract_deals_from_mcp_result(messages)
        assert deals is not None
        assert len(deals) == 1
        deal = deals[0]
        assert deal["item"] == 1
        assert deal["companyCode"] == "1010"
        assert deal["financialTransactionNumber"] == "1000000000264"
        assert deal["estimatedInterestRate"] == "1.0"
        assert deal["startTerm"] == "2025-01-02"
        assert deal["endTerm"] == "2025-03-29"

    def test_returns_none_when_no_mcp_list_tool_called(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        messages = [_fake_tool_message("load_skill_body", "some skill")]
        assert _extract_deals_from_mcp_result(messages) is None

    def test_returns_none_for_invalid_json(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        messages = [_fake_tool_message(self._LIST_TOOL, "not json")]
        assert _extract_deals_from_mcp_result(messages) is None

    def test_returns_empty_list_for_empty_results(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        messages = [_fake_tool_message(self._LIST_TOOL, self._odata_envelope([]))]
        assert _extract_deals_from_mcp_result(messages) == []

    def test_uses_last_mcp_list_call(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        first = self._odata_envelope([{"CompanyCode": "OLD"}])
        second = self._odata_envelope([{"CompanyCode": "NEW"}])
        messages = [
            _fake_tool_message(self._LIST_TOOL, first),
            _fake_tool_message(self._LIST_TOOL, second),
        ]
        deals = _extract_deals_from_mcp_result(messages)
        assert deals is not None
        assert deals[0]["companyCode"] == "NEW"

    def test_ignores_non_list_mcp_tools(self) -> None:
        from app.proposal.response_builder import _extract_deals_from_mcp_result

        envelope = self._odata_envelope([{"CompanyCode": "X"}])
        messages = [
            _fake_tool_message(
                "mcp_TreaFinMCP_V2_get_metadata_MFT",
                envelope,
            )
        ]
        assert _extract_deals_from_mcp_result(messages) is None


class BuildProposalResponseTests(unittest.TestCase):
    def test_builds_valid_proposal_response(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        result = build_proposal_response(
            deals=[_sample_deal()],
            increase_amount="1000000.00",
            payment_date="2026-04-03",
            structured=_make_structured(message="Here is the proposal."),
        )
        parsed = json.loads(result)
        assert parsed["status"] == "success"
        assert parsed["proposalCase"] == "amount_increase"
        assert parsed["message"] == "Here is the proposal."
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 1
        deal = parsed["proposalDetail"]["amountIncreaseDeals"][0]
        assert deal["financialTransactionNumber"] == "1000000000264"
        assert deal["increaseAmount"] == "1000000.00"
        assert deal["paymentDate"] == "2026-04-03"

    def test_builds_response_with_multiple_deals(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        deals = [
            _sample_deal(item=1),
            _sample_deal(
                item=2,
                financialTransactionNumber="1000000000503",
                percentageRate="2.7250000",
            ),
        ]
        result = build_proposal_response(
            deals=deals,
            increase_amount="1000000.00",
            payment_date="2026-04-03",
            structured=_make_structured(message="Two options found."),
        )
        parsed = json.loads(result)
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 2

    def test_includes_deals_with_missing_fields_using_defaults(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        deals = [
            {"item": 1, "companyCode": "1010"},
            _sample_deal(),
        ]
        result = build_proposal_response(
            deals=deals,
            increase_amount="1000000.00",
            payment_date="2026-04-03",
            structured=_make_structured(message="Partial results."),
        )
        parsed = json.loads(result)
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 2
        assert parsed["proposalDetail"]["amountIncreaseDeals"][0]["counterparty"] == ""

    def test_skips_non_dict_deals(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        deals = ["not a dict", _sample_deal()]
        result = build_proposal_response(
            deals=deals,
            increase_amount="1000000.00",
            payment_date="2026-04-03",
            structured=_make_structured(message="Mixed results."),
        )
        parsed = json.loads(result)
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 1


class BuildFallbackResponseTests(unittest.TestCase):
    def test_wraps_text_in_out_of_scope(self) -> None:
        from app.proposal.response_builder import build_fallback_response

        result = build_fallback_response("Some markdown text")
        parsed = json.loads(result)
        assert parsed["status"] == "error"
        assert parsed["proposalCase"] == "out_of_scope"
        assert parsed["message"] == "Some markdown text"


if __name__ == "__main__":
    unittest.main()
