from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.supervisor.types import (
    BusinessCase,
    ProposalItemAmountIncrease,
    SupervisorResponseEnvelope,
)

_ITEM_KWARGS: dict[str, object] = {
    "item": 1,
    "companyCode": "1000",
    "companyCodeName": "ACME Corp",
    "financialTransactionNumber": "FT-001",
    "counterparty": "CP-100",
    "counterpartyName": "Bank of Test",
    "startTerm": "2026-01-01",
    "endTerm": "2026-12-31",
    "percentageRate": "3.50",
    "interestMarkupMarkdownValue": "",
    "interestReference": "",
    "estimatedInterestRate": "3.50",
    "interestCategory": "02",
    "interestCategoryName": "Fixed Rate",
    "amountInTransactionCurrency": "1000000.00",
    "nominalAmountCurrency": "USD",
    "increaseAmount": "500000.00",
    "paymentDate": "2026-06-15",
}


class TestProposalItemAmountIncrease:
    def test_construction_with_all_fields(self) -> None:
        item = ProposalItemAmountIncrease(**_ITEM_KWARGS)
        assert item.item == 1
        assert item.companyCode == "1000"
        assert item.companyCodeName == "ACME Corp"
        assert item.financialTransactionNumber == "FT-001"
        assert item.percentageRate == "3.50"
        assert item.estimatedInterestRate == "3.50"
        assert item.interestCategory == "02"
        assert item.interestCategoryName == "Fixed Rate"
        assert item.interestMarkupMarkdownValue == ""
        assert item.interestReference == ""

    @pytest.mark.parametrize(
        "missing_field",
        [
            "companyCodeName",
            "counterparty",
            "counterpartyName",
            "nominalAmountCurrency",
            "estimatedInterestRate",
            "interestCategory",
            "interestCategoryName",
        ],
    )
    def test_missing_field_raises(self, missing_field: str) -> None:
        all_fields = dict(_ITEM_KWARGS)
        del all_fields[missing_field]
        with pytest.raises(ValidationError):
            ProposalItemAmountIncrease(**all_fields)

    def test_frozen(self) -> None:
        item = ProposalItemAmountIncrease(**_ITEM_KWARGS)
        with pytest.raises(ValidationError):
            item.companyCode = "2000"  # type: ignore[misc]

    def test_extra_forbid(self) -> None:
        with pytest.raises(ValidationError, match="extra"):
            ProposalItemAmountIncrease(
                **_ITEM_KWARGS,
                unexpectedField="bad",  # type: ignore[call-arg]
            )

    def test_old_types_removed(self) -> None:
        import app.supervisor.types as mod

        assert not hasattr(mod, "ProposalItemAmountIncreaseFixedRate")
        assert not hasattr(mod, "ProposalItemAmountIncreaseVariableRate")


class TestProposalItemPremature:
    _PREMATURE_KWARGS: dict[str, object] = {
        "item": 1,
        "companyCode": "1000",
        "companyCodeName": "Test Corp",
        "financialTransactionNumber": "FT-001",
        "counterparty": "CP-100",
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
    }

    def test_constructs_with_all_fields(self) -> None:
        from app.supervisor.types import ProposalItemPremature

        item = ProposalItemPremature(**self._PREMATURE_KWARGS)
        assert item.companyCode == "1000"
        assert item.percentageRate == "3.50"
        assert item.estimatedInterestRate == "3.50"
        assert item.interestCategory == "02"

    def test_extra_fields_rejected(self) -> None:
        from app.supervisor.types import ProposalItemPremature

        with pytest.raises(ValidationError):
            ProposalItemPremature(**self._PREMATURE_KWARGS, futureField="z")

    def test_frozen(self) -> None:
        from app.supervisor.types import ProposalItemPremature

        item = ProposalItemPremature(**self._PREMATURE_KWARGS)
        with pytest.raises(ValidationError):
            item.companyCode = "2000"  # type: ignore[misc]

    def test_old_types_removed(self) -> None:
        import app.supervisor.types as mod

        assert not hasattr(mod, "ProposalItemPrematureFixedRate")
        assert not hasattr(mod, "ProposalItemPrematureVariableRate")


class TestBusinessCase:
    def test_all_values_exist(self) -> None:
        assert BusinessCase.amount_increase == "amount_increase"
        assert BusinessCase.premature == "premature"
        assert BusinessCase.ambiguous == "ambiguous"

    def test_is_str_subclass(self) -> None:
        assert isinstance(BusinessCase.amount_increase, str)

    def test_has_exactly_three_members(self) -> None:
        assert len(BusinessCase) == 3


class TestSupervisorResponseEnvelope:
    def test_message_only(self) -> None:
        envelope = SupervisorResponseEnvelope(Message="Hello from supervisor")
        assert envelope.Message == "Hello from supervisor"
        assert envelope.AmountIncreaseProposals is None
        assert envelope.Case is None

    def test_with_proposal_data(self) -> None:
        items = [
            ProposalItemAmountIncrease(
                **{**_ITEM_KWARGS, "increaseAmount": "", "paymentDate": ""}
            )
        ]
        envelope = SupervisorResponseEnvelope(
            Message="Here are the proposals",
            AmountIncreaseProposals=items,
        )
        assert envelope.Message == "Here are the proposals"
        assert envelope.AmountIncreaseProposals is not None
        assert len(envelope.AmountIncreaseProposals) == 1
        assert envelope.AmountIncreaseProposals[0].companyCode == "1000"

    def test_with_business_case(self) -> None:
        envelope = SupervisorResponseEnvelope(
            Message="test",
            Case=BusinessCase.amount_increase,
        )
        assert envelope.Case == BusinessCase.amount_increase

    def test_business_case_defaults_to_none(self) -> None:
        envelope = SupervisorResponseEnvelope(Message="test")
        assert envelope.Case is None

    def test_frozen(self) -> None:
        envelope = SupervisorResponseEnvelope(Message="test")
        with pytest.raises(ValidationError):
            envelope.Message = "changed"  # type: ignore[misc]

    def test_extra_forbid(self) -> None:
        with pytest.raises(ValidationError, match="extra"):
            SupervisorResponseEnvelope(
                Message="test",
                badField="oops",  # type: ignore[call-arg]
            )

    def test_old_fields_removed(self) -> None:
        assert "FixedRateProposals" not in SupervisorResponseEnvelope.model_fields
        assert "VariableRateProposals" not in SupervisorResponseEnvelope.model_fields
        assert (
            "PrematureVariableRateProposals"
            not in SupervisorResponseEnvelope.model_fields
        )

    def test_serialization_roundtrip(self) -> None:
        items = [
            ProposalItemAmountIncrease(
                **{**_ITEM_KWARGS, "increaseAmount": "", "paymentDate": ""}
            )
        ]
        envelope = SupervisorResponseEnvelope(
            Message="Roundtrip test",
            AmountIncreaseProposals=items,
            Case=BusinessCase.amount_increase,
        )
        json_str = envelope.model_dump_json()
        parsed = json.loads(json_str)
        assert parsed["Message"] == "Roundtrip test"
        assert parsed["AmountIncreaseProposals"] is not None
        assert len(parsed["AmountIncreaseProposals"]) == 1
        assert parsed["Case"] == "amount_increase"

    def test_message_required(self) -> None:
        with pytest.raises(ValidationError):
            SupervisorResponseEnvelope()  # type: ignore[call-arg]
