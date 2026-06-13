from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.changer.hitl.types import HumanActionRequest

PendingDecisionKind = Literal[
    "approved",
    "rejected",
    "edit_requested",
    "question",
    "needs_transaction_anchor",
    "no_matching_transaction",
    "ambiguous",
]


class PendingActionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    kind: PendingDecisionKind
    pending_action_id: str | None = None
    user_message: str


def route_pending_action_message(
    user_message: str, pending_actions: tuple[HumanActionRequest, ...]
) -> PendingActionDecision:
    normalized = user_message.casefold()
    matches = tuple(
        action
        for action in pending_actions
        if action.financial_transaction_number.casefold() in normalized
    )
    if not matches:
        if _contains_any(normalized, _APPROVAL_TERMS):
            mentioned_other_transaction = "ft-" in normalized
            if mentioned_other_transaction:
                return PendingActionDecision(
                    kind="no_matching_transaction", user_message=user_message
                )
            return PendingActionDecision(
                kind="needs_transaction_anchor", user_message=user_message
            )
        return PendingActionDecision(kind="ambiguous", user_message=user_message)

    if len(matches) > 1:
        return PendingActionDecision(
            kind="ambiguous",
            user_message=user_message,
        )

    action = matches[0]
    if _contains_any(normalized, _REJECTION_TERMS):
        return PendingActionDecision(
            kind="rejected",
            pending_action_id=action.pending_action_id,
            user_message=user_message,
        )
    if _contains_any(normalized, _EDIT_TERMS):
        return PendingActionDecision(
            kind="edit_requested",
            pending_action_id=action.pending_action_id,
            user_message=user_message,
        )
    if _contains_any(normalized, _QUESTION_TERMS) or "?" in user_message or "？" in user_message:
        return PendingActionDecision(
            kind="question",
            pending_action_id=action.pending_action_id,
            user_message=user_message,
        )
    if _contains_any(normalized, _APPROVAL_TERMS):
        return PendingActionDecision(
            kind="approved",
            pending_action_id=action.pending_action_id,
            user_message=user_message,
        )
    return PendingActionDecision(
        kind="ambiguous",
        pending_action_id=action.pending_action_id,
        user_message=user_message,
    )


def _contains_any(message: str, terms: tuple[str, ...]) -> bool:
    return any(term in message for term in terms)


_APPROVAL_TERMS = (
    "approve",
    "approved",
    "confirm",
    "execute",
    "proceed",
    "go ahead",
    "book it",
    "yes",
    "ok",
    "okay",
    "确认",
    "批准",
    "执行",
    "可以",
    "同意",
    "approuve",
    "oui",
    "genehmige",
    "bestätige",
    "aprobar",
    "apruebo",
    "承認",
)
_REJECTION_TERMS = (
    "no",
    "cancel",
    "reject",
    "stop",
    "do not",
    "don't",
    "不要",
    "取消",
    "拒绝",
)
_EDIT_TERMS = (
    "change",
    "modify",
    "update",
    "instead",
    "to ",
    "改",
    "修改",
    "换成",
)
_QUESTION_TERMS = (
    "can you",
    "explain",
    "why",
    "what",
    "how",
    "question",
    "吗",
    "么",
)

