from __future__ import annotations

import json
import unittest

from pydantic import ValidationError

_DEAL_KWARGS = {
    "item": 1,
    "companyCode": "1000",
    "companyCodeName": "Test Corp",
    "financialTransactionNumber": "FT-001",
    "counterparty": "CP-001",
    "counterpartyName": "Bank A",
    "startTerm": "2026-01-01",
    "endTerm": "2026-12-31",
    "percentageRate": "3.50",
    "interestMarkupMarkdownValue": "",
    "interestReference": "",
    "estimatedInterestRate": "3.50",
    "interestCategory": "02",
    "interestCategoryName": "Fixed Rate",
    "amountInTransactionCurrency": "500000.00",
    "nominalAmountCurrency": "EUR",
    "increaseAmount": "500000.00",
    "paymentDate": "2026-06-01",
}


class ProposalTypesModuleExportsTests(unittest.TestCase):
    def test_module_does_not_export_dead_code(self) -> None:
        import app.proposal.types as mod

        self.assertFalse(hasattr(mod, "ProposalInput"))
        self.assertFalse(hasattr(mod, "UserKeywords"))
        self.assertFalse(hasattr(mod, "parse_proposal_input"))

    def test_variable_rate_type_removed(self) -> None:
        import app.proposal.types as mod

        self.assertFalse(hasattr(mod, "ProposalDealAmountIncreaseVariableRate"))


class ProposalResponseTests(unittest.TestCase):
    def test_success_with_detail(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
            ProposalResponse,
        )

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[deal],
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        resp = ProposalResponse(
            status="success",
            message="Found 1 deal",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        self.assertEqual(resp.status, "success")
        self.assertIsNotNone(resp.proposalDetail)
        self.assertEqual(len(resp.proposalDetail.amountIncreaseDeals), 1)
        self.assertEqual(resp.proposalDetail.amountIncreaseDeals[0].companyCode, "1000")

    def test_awaiting_input_minimal(self) -> None:
        from app.proposal.types import ProposalResponse

        resp = ProposalResponse(
            status="awaiting_input",
            message="Please provide company_code.",
            proposalCase="amount_increase",
        )
        self.assertEqual(resp.status, "awaiting_input")
        self.assertIsNone(resp.proposalDetail)
        self.assertEqual(resp.proposalCase, "amount_increase")

    def test_frozen(self) -> None:
        from app.proposal.types import ProposalResponse

        resp = ProposalResponse(
            status="success", message="done", proposalCase="amount_increase"
        )
        with self.assertRaises(Exception):
            resp.status = "error"  # type: ignore[misc]

    def test_deal_rejects_extra_fields(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDealAmountIncrease(**_DEAL_KWARGS, customField="extra-value")

    def test_response_rejects_extra_fields(self) -> None:
        from app.proposal.types import ProposalResponse

        with self.assertRaises(ValidationError):
            ProposalResponse(
                status="success",
                message="ok",
                proposalCase="amount_increase",
                newSkillField="future-data",
            )

    def test_status_rejects_invalid(self) -> None:
        from app.proposal.types import ProposalResponse

        with self.assertRaises(ValidationError):
            ProposalResponse(status="invalid_status", message="bad")

    def test_roundtrip_json(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
            ProposalResponse,
        )

        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[
                ProposalDealAmountIncrease(
                    **{
                        **_DEAL_KWARGS,
                        "increaseAmount": "100.00",
                        "paymentDate": "2026-01-01",
                    }
                )
            ],
            increaseAmount="100.00",
            paymentDate="2026-01-01",
        )
        resp = ProposalResponse(
            status="success",
            message="ok",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        data = json.loads(resp.model_dump_json())
        self.assertEqual(data["status"], "success")
        self.assertEqual(
            data["proposalDetail"]["amountIncreaseDeals"][0]["companyCode"], "1000"
        )

    def test_followup_status(self) -> None:
        from app.proposal.types import ProposalResponse

        resp = ProposalResponse(
            status="followup",
            message="Need clarification",
            proposalCase="amount_increase",
        )
        self.assertEqual(resp.status, "followup")

    def test_error_status(self) -> None:
        from app.proposal.types import ProposalResponse

        resp = ProposalResponse(
            status="error",
            message="Something went wrong",
            proposalCase="amount_increase",
        )
        self.assertEqual(resp.status, "error")


class ProposalDetailAmountIncreaseTests(unittest.TestCase):
    def test_construct_with_fields(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        detail = ProposalDetailAmountIncrease(
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        self.assertEqual(detail.increaseAmount, "500000.00")
        self.assertEqual(detail.paymentDate, "2026-06-01")
        self.assertEqual(detail.amountIncreaseDeals, [])

    def test_construct_with_deals_list(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
        )

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[deal],
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        self.assertEqual(len(detail.amountIncreaseDeals), 1)
        self.assertEqual(detail.amountIncreaseDeals[0].companyCode, "1000")

    def test_deal_has_all_rate_fields(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        self.assertEqual(deal.percentageRate, "3.50")
        self.assertEqual(deal.interestMarkupMarkdownValue, "")
        self.assertEqual(deal.interestReference, "")
        self.assertEqual(deal.estimatedInterestRate, "3.50")
        self.assertEqual(deal.interestCategory, "02")
        self.assertEqual(deal.interestCategoryName, "Fixed Rate")

    def test_roundtrip_json(self) -> None:
        from app.proposal.types import (
            ProposalDealAmountIncrease,
            ProposalDetailAmountIncrease,
            ProposalResponse,
        )

        detail = ProposalDetailAmountIncrease(
            amountIncreaseDeals=[
                ProposalDealAmountIncrease(
                    **{
                        **_DEAL_KWARGS,
                        "increaseAmount": "100.00",
                        "paymentDate": "2026-01-01",
                    }
                )
            ],
            increaseAmount="100.00",
            paymentDate="2026-01-01",
        )
        resp = ProposalResponse(
            status="success",
            message="ok",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        data = json.loads(resp.model_dump_json())
        self.assertEqual(len(data["proposalDetail"]["amountIncreaseDeals"]), 1)
        self.assertEqual(
            data["proposalDetail"]["amountIncreaseDeals"][0]["estimatedInterestRate"],
            "3.50",
        )

    def test_frozen(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        detail = ProposalDetailAmountIncrease(
            increaseAmount="100.00",
            paymentDate="2026-01-01",
        )
        with self.assertRaises(Exception):
            detail.increaseAmount = "999.00"  # type: ignore[misc]

    def test_rejects_bad_amount(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDetailAmountIncrease(increaseAmount="abc")

    def test_rejects_bad_date(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDetailAmountIncrease(paymentDate="01-01-2026")

    def test_detail_rejects_extra_fields(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDetailAmountIncrease(futureField="x")

    def test_no_longer_has_proposal_list_field(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        self.assertNotIn("proposalList", ProposalDetailAmountIncrease.model_fields)

    def test_no_longer_has_fixed_variable_split(self) -> None:
        from app.proposal.types import ProposalDetailAmountIncrease

        self.assertNotIn(
            "amountIncreaseFixedRate", ProposalDetailAmountIncrease.model_fields
        )
        self.assertNotIn(
            "amountIncreaseVariableRate", ProposalDetailAmountIncrease.model_fields
        )


class ProposalDealAmountIncreaseValidationTests(unittest.TestCase):
    def test_deal_does_not_declare_first_mainflow_type(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        self.assertNotIn("firstMainflowType", ProposalDealAmountIncrease.model_fields)

    def test_deal_valid_date_format(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        self.assertEqual(deal.startTerm, "2026-01-01")

    def test_deal_rejects_bad_date(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDealAmountIncrease(**{**_DEAL_KWARGS, "startTerm": "01-01-2026"})

    def test_deal_allows_empty_date(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(
            **{**_DEAL_KWARGS, "startTerm": "", "endTerm": ""}
        )
        self.assertEqual(deal.startTerm, "")

    def test_deal_valid_percentage_rate(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        self.assertEqual(deal.percentageRate, "3.50")

    def test_deal_rejects_bad_rate(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDealAmountIncrease(**{**_DEAL_KWARGS, "percentageRate": "abc"})

    def test_deal_valid_amount(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(
            **{**_DEAL_KWARGS, "amountInTransactionCurrency": "1000000.00"}
        )
        self.assertEqual(deal.amountInTransactionCurrency, "1000000.00")

    def test_deal_rejects_bad_amount(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        with self.assertRaises(ValidationError):
            ProposalDealAmountIncrease(
                **{**_DEAL_KWARGS, "amountInTransactionCurrency": "abc"}
            )

    def test_deal_allows_empty_variable_fields_for_fixed(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(**_DEAL_KWARGS)
        self.assertEqual(deal.interestMarkupMarkdownValue, "")
        self.assertEqual(deal.interestReference, "")

    def test_deal_variable_rate_style(self) -> None:
        from app.proposal.types import ProposalDealAmountIncrease

        deal = ProposalDealAmountIncrease(
            **{
                **_DEAL_KWARGS,
                "percentageRate": "",
                "interestMarkupMarkdownValue": "0.50",
                "interestReference": "EURIBOR-3M",
                "estimatedInterestRate": "1.25",
                "interestCategory": "03",
                "interestCategoryName": "Variable Rate",
            }
        )
        self.assertEqual(deal.interestMarkupMarkdownValue, "0.50")
        self.assertEqual(deal.interestReference, "EURIBOR-3M")
        self.assertEqual(deal.estimatedInterestRate, "1.25")
        self.assertEqual(deal.percentageRate, "")


class ProposalDetailPlaceholderTests(unittest.TestCase):
    def test_premature_placeholder_constructs(self) -> None:
        from app.proposal.types import ProposalDetailPremature

        detail = ProposalDetailPremature()
        self.assertIsNotNone(detail)
        self.assertEqual(detail.prematureDeals, [])

    def test_premature_extra_fields_rejected(self) -> None:
        from app.proposal.types import ProposalDetailPremature

        with self.assertRaises(ValidationError):
            ProposalDetailPremature(futureField="z")


class ProposalResponseDetailTests(unittest.TestCase):
    def test_response_with_detail_attached(self) -> None:
        from app.proposal.types import (
            ProposalDetailAmountIncrease,
            ProposalResponse,
        )

        detail = ProposalDetailAmountIncrease(
            increaseAmount="500000.00",
            paymentDate="2026-06-01",
        )
        resp = ProposalResponse(
            status="success",
            message="ok",
            proposalCase="amount_increase",
            proposalDetail=detail,
        )
        self.assertIsNotNone(resp.proposalDetail)
        self.assertEqual(resp.proposalDetail.increaseAmount, "500000.00")

    def test_response_defaults_detail_to_none(self) -> None:
        from app.proposal.types import ProposalResponse

        resp = ProposalResponse(
            status="success",
            message="ok",
            proposalCase="amount_increase",
        )
        self.assertIsNone(resp.proposalDetail)

    def test_response_no_longer_has_top_level_proposal_list(self) -> None:
        from app.proposal.types import ProposalResponse

        self.assertNotIn("proposal", ProposalResponse.model_fields)
        self.assertNotIn("increaseAmount", ProposalResponse.model_fields)
        self.assertNotIn("paymentDate", ProposalResponse.model_fields)

    def test_response_accepts_premature_detail(self) -> None:
        from app.proposal.types import ProposalDetailPremature, ProposalResponse

        detail = ProposalDetailPremature()
        resp = ProposalResponse(
            status="success",
            message="ok",
            proposalCase="premature",
            proposalDetail=detail,
        )
        self.assertIsNotNone(resp.proposalDetail)


class ProposalDealPlaceholderTests(unittest.TestCase):
    def test_premature_deal_constructs(self) -> None:
        from app.proposal.types import ProposalDealPremature

        deal = ProposalDealPremature(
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
        )
        self.assertEqual(deal.companyCode, "1000")
        self.assertEqual(deal.estimatedInterestRate, "3.50")
        self.assertEqual(deal.interestCategory, "02")

    def test_premature_deal_rejects_extra_fields(self) -> None:
        from app.proposal.types import ProposalDealPremature

        with self.assertRaises(ValidationError):
            ProposalDealPremature(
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
                futureField="z",
            )

    def test_premature_variable_rate_type_removed(self) -> None:
        import app.proposal.types as mod

        self.assertFalse(hasattr(mod, "ProposalDealPrematureVariableRate"))

    def test_premature_detail_no_longer_has_fixed_variable_split(self) -> None:
        from app.proposal.types import ProposalDetailPremature

        self.assertNotIn("prematureFixedRate", ProposalDetailPremature.model_fields)
        self.assertNotIn("prematureVariableRate", ProposalDetailPremature.model_fields)
        self.assertIn("prematureDeals", ProposalDetailPremature.model_fields)

    def test_old_proposal_deal_name_removed(self) -> None:
        import app.proposal.types as mod

        self.assertFalse(hasattr(mod, "ProposalDeal"))


if __name__ == "__main__":
    unittest.main()
