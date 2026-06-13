from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.common.types import AmountStr, DateStr, NumericStr

ProposalCase = Literal["amount_increase", "premature", "out_of_scope"]

ProposalStatus = Literal["success", "awaiting_input", "followup", "error"]

ProposalUiIntent = Literal["show_proposals", "message_only"]


class ProposalDealAmountIncrease(BaseModel):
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


class ProposalDealPremature(BaseModel):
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


class ProposalDetailAmountIncrease(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    amountIncreaseDeals: list[ProposalDealAmountIncrease] = Field(default_factory=list)
    increaseAmount: AmountStr
    paymentDate: DateStr


class ProposalDetailPremature(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    prematureDeals: list[ProposalDealPremature] = Field(default_factory=list)


class ProposalResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: ProposalStatus
    proposalCase: ProposalCase
    proposalDetail: ProposalDetailAmountIncrease | ProposalDetailPremature | None = None
    message: str = ""
    ui_intent: ProposalUiIntent = "message_only"
