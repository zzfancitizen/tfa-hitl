from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PendingActionStatus = Literal[
    "pending",
    "approved",
    "executed",
    "rejected",
    "superseded",
    "expired",
]


class HumanActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    pending_action_id: str = Field(min_length=1)
    context_id: str = Field(min_length=1)
    agent_name: Literal["changer"]
    action_name: Literal["change_amount_increase", "premature_payment"]
    case: Literal["amount_increase", "premature"]
    financial_transaction_number: str = Field(min_length=1)
    display_summary: str = Field(min_length=1)
    action_args: dict[str, str | bool]
    status: PendingActionStatus
    created_at: str = Field(min_length=1)
    updated_at: str = Field(min_length=1)
    expires_at: str = Field(min_length=1)
    created_by_message: str = ""

