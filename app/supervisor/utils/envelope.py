from __future__ import annotations

import json
import logging

from app.supervisor.types import (
    ActionResult,
    BusinessCase,
    ProposalItemAmountIncrease,
    ProposalItemPremature,
    SupervisorResponseEnvelope,
)

logger = logging.getLogger(__name__)


def _extract_content_strings(content: object) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text", "")
                if text:
                    parts.append(str(text))
        return parts
    return [str(content)]


_BUSINESS_CASE_MAP: dict[str, BusinessCase] = {
    "amount_increase": BusinessCase.amount_increase,
    "premature": BusinessCase.premature,
}


def _parse_dispatch_preview(content: str) -> dict[str, object] | None:
    try:
        outer = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(outer, dict):
        return None
    preview_raw = outer.get("preview")
    if not isinstance(preview_raw, str):
        return None
    try:
        parsed = json.loads(preview_raw)
        if not isinstance(parsed, dict):
            return None
        return parsed
    except (json.JSONDecodeError, TypeError):
        logger.warning(
            "envelope.preview_parse_failed", extra={"preview": preview_raw[:200]}
        )
        return None


def _extract_amount_increase_proposal_items(
    preview: dict[str, object],
) -> list[ProposalItemAmountIncrease] | None:
    if preview.get("status") != "success":
        return None
    detail = preview.get("proposalDetail")
    if not isinstance(detail, dict):
        return None
    proposal_list = detail.get("amountIncreaseDeals")
    if not isinstance(proposal_list, list) or len(proposal_list) == 0:
        return None
    items: list[ProposalItemAmountIncrease] = []
    for raw_deal in proposal_list:
        if not isinstance(raw_deal, dict):
            continue
        try:
            items.append(ProposalItemAmountIncrease(**raw_deal))
        except (ValueError, TypeError):
            logger.warning(
                "envelope.invalid_proposal_deal",
                extra={"deal": str(raw_deal)[:200]},
            )
            continue
    return items if items else None


def _extract_premature_proposal_items(
    preview: dict[str, object],
) -> list[ProposalItemPremature] | None:
    if preview.get("status") != "success":
        return None
    detail = preview.get("proposalDetail")
    if not isinstance(detail, dict):
        return None
    premature_list = detail.get("prematureDeals")
    if not isinstance(premature_list, list) or len(premature_list) == 0:
        return None
    items: list[ProposalItemPremature] = []
    for raw_deal in premature_list:
        if not isinstance(raw_deal, dict):
            continue
        try:
            items.append(ProposalItemPremature(**raw_deal))
        except (ValueError, TypeError):
            logger.warning(
                "envelope.invalid_premature_deal",
                extra={"deal": str(raw_deal)[:200]},
            )
            continue
    return items if items else None


def _extract_business_case(
    preview: dict[str, object],
) -> BusinessCase | None:
    case_str = preview.get("proposalCase") or preview.get("changeCase")
    if not isinstance(case_str, str):
        return None
    return _BUSINESS_CASE_MAP.get(case_str)


# --- Legacy inference logic (commented out, replaced by ui_intent) ---
#
# def _extract_action_result(
#     preview: dict[str, object],
#     has_proposals: bool,
# ) -> ActionResult | None:
#     status = preview.get("status")
#     if status == "error":
#         return ActionResult.error
#     if status == "success" and not has_proposals:
#         return ActionResult.success
#     return None
#
#
# _NON_TERMINAL_STATUSES = frozenset(("awaiting_input", "followup", "await_confirm"))
#
#
# def _apply_display_exclusion_rules(
#     amount_increase_items: list[ProposalItemAmountIncrease] | None,
#     premature_items: list[ProposalItemPremature] | None,
#     action_result: ActionResult | None,
#     last_preview_status: str | None,
# ) -> tuple[
#     list[ProposalItemAmountIncrease] | None,
#     list[ProposalItemPremature] | None,
#     ActionResult | None,
# ]:
#     if last_preview_status in _NON_TERMINAL_STATUSES:
#         return None, None, None
#
#     if action_result is not None:
#         return None, None, action_result
#
#     return (
#         amount_increase_items,
#         premature_items,
#         None,
#     )
# --- End legacy ---


def compose_response_envelope(
    final_text: str,
    messages: list[object],
) -> SupervisorResponseEnvelope:
    last_ui_intent: str = "message_only"
    last_proposals_preview: dict[str, object] | None = None
    last_change_preview: dict[str, object] | None = None

    for msg in messages:
        raw_content = getattr(msg, "content", "")
        for text in _extract_content_strings(raw_content):
            preview = _parse_dispatch_preview(text)
            if preview is None:
                continue

            ui_intent = preview.get("ui_intent", "message_only")
            last_ui_intent = ui_intent
            logger.info(
                "envelope.preview_detected",
                extra={
                    "ui_intent": ui_intent,
                    "status": preview.get("status"),
                    "proposalCase": preview.get("proposalCase"),
                    "changeCase": preview.get("changeCase"),
                    "has_proposalDetail": "proposalDetail" in preview,
                },
            )

            if ui_intent == "show_proposals":
                last_proposals_preview = preview
            elif ui_intent == "show_change_result":
                last_change_preview = preview

    amount_increase_items: list[ProposalItemAmountIncrease] | None = None
    premature_items: list[ProposalItemPremature] | None = None
    business_case: BusinessCase | None = None
    action_result: ActionResult | None = None

    if last_ui_intent == "show_proposals" and last_proposals_preview is not None:
        amount_increase_items = _extract_amount_increase_proposal_items(
            last_proposals_preview
        )
        premature_items = _extract_premature_proposal_items(last_proposals_preview)
        business_case = _extract_business_case(last_proposals_preview)

    elif last_ui_intent == "show_change_result" and last_change_preview is not None:
        status = last_change_preview.get("status")
        action_result = (
            ActionResult.error if status == "error" else ActionResult.success
        )
        business_case = _extract_business_case(last_change_preview)

    logger.info(
        "envelope.composed",
        extra={
            "last_ui_intent": last_ui_intent,
            "has_proposals": amount_increase_items is not None,
            "has_premature": premature_items is not None,
            "case": business_case.value if business_case else None,
            "action": action_result.value if action_result else None,
        },
    )

    return SupervisorResponseEnvelope(
        Message=final_text,
        AmountIncreaseProposals=amount_increase_items,
        PrematureProposals=premature_items,
        Case=business_case,
        Action=action_result,
    )
