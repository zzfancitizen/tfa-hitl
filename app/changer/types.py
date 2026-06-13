from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.common.types import DateStr  # noqa: F401 — re-exported for tests

ChangerCase = Literal["amount_increase", "premature", "out_of_scope"]

ChangerStatus = Literal[
    "success", "awaiting_input", "followup", "error", "await_confirm"
]

ChangerUiIntent = Literal["show_change_result", "message_only"]


class ChangerResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: ChangerStatus
    message: str = ""
    changeCase: ChangerCase
    ui_intent: ChangerUiIntent = "message_only"
