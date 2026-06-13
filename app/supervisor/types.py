from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict

from app.common.types import AmountStr, DateStr, NumericStr


class BusinessCase(str, Enum):
    amount_increase = "amount_increase"
    premature = "premature"
    ambiguous = "ambiguous"


class ActionResult(str, Enum):
    success = "success"
    error = "error"


class ProposalItemAmountIncrease(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item: int
    companyCode: str
    companyCodeName: str
    financialTransactionNumber: str
    counterparty: str
    counterpartyName: str
    startTerm: DateStr
    endTerm: DateStr
    percentageRate: NumericStr
    interestMarkupMarkdownValue: NumericStr
    interestReference: str
    estimatedInterestRate: NumericStr
    interestCategory: str
    interestCategoryName: str
    amountInTransactionCurrency: AmountStr
    nominalAmountCurrency: str
    increaseAmount: AmountStr
    paymentDate: DateStr


class ProposalItemPremature(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item: int
    companyCode: str
    companyCodeName: str
    financialTransactionNumber: str
    counterparty: str
    counterpartyName: str
    startTerm: DateStr
    endTerm: DateStr
    percentageRate: NumericStr
    interestMarkupMarkdownValue: NumericStr
    interestReference: str
    estimatedInterestRate: NumericStr
    interestCategory: str
    interestCategoryName: str
    amountInTransactionCurrency: AmountStr
    nominalAmountCurrency: str


class SupervisorResponseEnvelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    Message: str
    AmountIncreaseProposals: list[ProposalItemAmountIncrease] | None = None
    PrematureProposals: list[ProposalItemPremature] | None = None
    Case: BusinessCase | None = None
    Action: ActionResult | None = None
