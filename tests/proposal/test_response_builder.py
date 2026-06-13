from __future__ import annotations

import json
import unittest

from app.proposal.types import ProposalResponse


def _structured(
    message: str = "msg",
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


def _deal(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "item": 1,
        "companyCode": "1010",
        "companyCodeName": "Company A",
        "financialTransactionNumber": "100000001",
        "counterparty": "10537001",
        "counterpartyName": "Deutsche Bank",
        "startTerm": "2026-01-01",
        "endTerm": "2026-04-01",
        "percentageRate": "1.5",
        "interestMarkupMarkdownValue": "",
        "interestReference": "",
        "estimatedInterestRate": "1.5",
        "interestCategory": "02",
        "interestCategoryName": "Fixed Rate",
        "amountInTransactionCurrency": "50000.00",
        "nominalAmountCurrency": "EUR",
    }
    return {**base, **overrides}


class TestBuildProposalResponse(unittest.TestCase):
    def test_returns_valid_json_string(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        result = build_proposal_response(
            deals=[_deal()],
            increase_amount="10000.00",
            payment_date="2026-05-01",
            structured=_structured(message="Here is the proposal."),
        )
        assert isinstance(result, str)
        json.loads(result)

    def test_status_is_success_and_case_is_amount_increase(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[_deal()],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(),
            )
        )
        assert parsed["status"] == "success"
        assert parsed["proposalCase"] == "amount_increase"

    def test_increase_amount_and_payment_date_injected_into_each_deal(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[_deal()],
                increase_amount="99999.99",
                payment_date="2026-06-30",
                structured=_structured(),
            )
        )
        deal = parsed["proposalDetail"]["amountIncreaseDeals"][0]
        assert deal["increaseAmount"] == "99999.99"
        assert deal["paymentDate"] == "2026-06-30"

    def test_deal_includes_all_rate_fields(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        variable_deal = _deal(
            percentageRate="",
            interestMarkupMarkdownValue="0.25",
            interestReference="EURIBOR-3M",
            estimatedInterestRate="1.25",
            interestCategory="03",
            interestCategoryName="Variable Rate",
        )
        parsed = json.loads(
            build_proposal_response(
                deals=[variable_deal],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(),
            )
        )
        deal = parsed["proposalDetail"]["amountIncreaseDeals"][0]
        assert deal["interestReference"] == "EURIBOR-3M"
        assert deal["interestMarkupMarkdownValue"] == "0.25"
        assert deal["estimatedInterestRate"] == "1.25"
        assert deal["interestCategory"] == "03"

    def test_llm_message_preserved_in_output(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(message="Custom LLM message."),
            )
        )
        assert parsed["message"] == "Custom LLM message."

    def test_non_dict_deals_are_skipped(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=["not-a-dict", _deal()],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(),
            )
        )
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 1

    def test_empty_deals_builds_valid_response(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(message="Empty."),
            )
        )
        assert parsed["proposalDetail"]["amountIncreaseDeals"] == []

    def test_multiple_deals_all_included(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        deals = [
            _deal(item=1),
            _deal(item=2, financialTransactionNumber="100000009"),
        ]
        parsed = json.loads(
            build_proposal_response(
                deals=deals,
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(),
            )
        )
        assert len(parsed["proposalDetail"]["amountIncreaseDeals"]) == 2

    def test_ui_intent_show_proposals_passed_through(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[_deal()],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(ui_intent="show_proposals"),
            )
        )
        assert parsed["ui_intent"] == "show_proposals"

    def test_ui_intent_message_only_passed_through(self) -> None:
        from app.proposal.response_builder import build_proposal_response

        parsed = json.loads(
            build_proposal_response(
                deals=[_deal()],
                increase_amount="10000.00",
                payment_date="2026-05-01",
                structured=_structured(ui_intent="message_only"),
            )
        )
        assert parsed["ui_intent"] == "message_only"


class TestBuildFallbackResponse(unittest.TestCase):
    def test_returns_error_status_and_out_of_scope_case(self) -> None:
        from app.proposal.response_builder import build_fallback_response

        parsed = json.loads(build_fallback_response("Outside scope."))
        assert parsed["status"] == "error"
        assert parsed["proposalCase"] == "out_of_scope"
        assert parsed["message"] == "Outside scope."

    def test_preserves_empty_message(self) -> None:
        from app.proposal.response_builder import build_fallback_response

        parsed = json.loads(build_fallback_response(""))
        assert parsed["message"] == ""

    def test_returns_valid_json(self) -> None:
        from app.proposal.response_builder import build_fallback_response

        result = build_fallback_response("Some text.")
        assert isinstance(result, str)
        json.loads(result)

    def test_fallback_includes_message_only_ui_intent(self) -> None:
        from app.proposal.response_builder import build_fallback_response

        parsed = json.loads(build_fallback_response("Error."))
        assert parsed["ui_intent"] == "message_only"


class TestBuildPrematureProposalResponse(unittest.TestCase):
    def _premature_deal(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {
            "item": 1,
            "companyCode": "1010",
            "companyCodeName": "Company A",
            "financialTransactionNumber": "100000003",
            "counterparty": "10537001",
            "counterpartyName": "Deutsche Bank",
            "startTerm": "2026-01-01",
            "endTerm": "2026-04-01",
            "percentageRate": "2.0",
            "interestMarkupMarkdownValue": "",
            "interestReference": "",
            "estimatedInterestRate": "2.0",
            "interestCategory": "02",
            "interestCategoryName": "Fixed Rate",
            "amountInTransactionCurrency": "75000.00",
            "nominalAmountCurrency": "EUR",
        }
        return {**base, **overrides}

    def test_returns_success_and_premature_case(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=[self._premature_deal()],
                structured=_structured(
                    message="Premature repayment proposed.", proposal_case="premature"
                ),
            )
        )
        assert parsed["status"] == "success"
        assert parsed["proposalCase"] == "premature"

    def test_premature_deals_included(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=[self._premature_deal()],
                structured=_structured(),
            )
        )
        assert len(parsed["proposalDetail"]["prematureDeals"]) == 1

    def test_premature_deals_have_no_increase_amount_or_payment_date(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=[self._premature_deal()],
                structured=_structured(),
            )
        )
        deal = parsed["proposalDetail"]["prematureDeals"][0]
        assert "increaseAmount" not in deal
        assert "paymentDate" not in deal

    def test_non_dict_deals_are_skipped(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=["not-a-dict", self._premature_deal()],
                structured=_structured(),
            )
        )
        assert len(parsed["proposalDetail"]["prematureDeals"]) == 1

    def test_empty_deals_produce_valid_response(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=[],
                structured=_structured(
                    message="Nothing found.", proposal_case="premature"
                ),
            )
        )
        assert parsed["proposalDetail"]["prematureDeals"] == []

    def test_ui_intent_passed_through_for_premature(self) -> None:
        from app.proposal.response_builder import build_premature_proposal_response

        parsed = json.loads(
            build_premature_proposal_response(
                deals=[self._premature_deal()],
                structured=_structured(
                    ui_intent="show_proposals", proposal_case="premature"
                ),
            )
        )
        assert parsed["ui_intent"] == "show_proposals"


if __name__ == "__main__":
    unittest.main()
