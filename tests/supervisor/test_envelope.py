from __future__ import annotations

import json

import pytest

from app.supervisor.utils.envelope import compose_response_envelope
from app.supervisor.types import (
    BusinessCase,
    SupervisorResponseEnvelope,
)


def _make_proposal_preview(
    *,
    status: str = "success",
    proposal_case: str = "amount_increase",
    deals: list[dict[str, object]] | None = None,
    increase_amount: str = "500000.00",
    payment_date: str = "2026-06-15",
    message: str = "",
    ui_intent: str = "show_proposals",
) -> str:
    if deals is None:
        deals = [
            {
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
                "increaseAmount": increase_amount,
                "paymentDate": payment_date,
            },
        ]
    return json.dumps(
        {
            "status": status,
            "proposalCase": proposal_case,
            "proposalDetail": {
                "amountIncreaseDeals": deals,
                "increaseAmount": increase_amount,
                "paymentDate": payment_date,
            },
            "message": message,
            "ui_intent": ui_intent,
        }
    )


def _make_changer_preview(
    *,
    status: str = "await_confirm",
    change_case: str = "amount_increase",
    confirm_form: dict[str, str] | None = None,
    message: str = "",
    ui_intent: str = "message_only",
) -> str:
    if confirm_form is None:
        confirm_form = {
            "companyCode": "1000",
            "financialTransactionNumber": "FT-001",
            "counterparty": "CP-100",
            "increasedAmount": "500000.00",
            "currency": "USD",
            "paymentDate": "2026-06-15",
            "startTerm": "2026-01-01",
            "endTerm": "2026-12-31",
            "percentageRate": "3.50",
        }
    return json.dumps(
        {
            "status": status,
            "changeCase": change_case,
            "confirmForm": confirm_form,
            "message": message,
            "ui_intent": ui_intent,
        }
    )


def _make_dispatch_tool_content(
    target: str,
    preview: str,
) -> str:
    return json.dumps(
        {
            "dispatch_plan": {
                "target_agent_name": target,
                "reason_for_dispatch": "test",
                "normalized_user_request": "test request",
                "context_id": "ctx-1",
                "case_context": None,
            },
            "preview": preview,
        }
    )


def _tool_message(content: str) -> object:
    from langchain_core.messages import ToolMessage

    return ToolMessage(content=content, tool_call_id="tc-test")


def _ai_message(content: str) -> object:
    from langchain_core.messages import AIMessage

    return AIMessage(content=content)


class TestComposeResponseEnvelopeMessageOnly:
    def test_no_messages_returns_message_only(self) -> None:
        result = compose_response_envelope("Hello world", [])
        assert isinstance(result, SupervisorResponseEnvelope)
        assert result.Message == "Hello world"
        assert result.AmountIncreaseProposals is None
        assert result.Case is None

    def test_ai_messages_only_returns_message_only(self) -> None:
        messages = [_ai_message("Some AI response")]
        result = compose_response_envelope("Final text", messages)
        assert result.Message == "Final text"
        assert result.AmountIncreaseProposals is None
        assert result.Case is None


class TestComposeResponseEnvelopeProposal:
    def test_extracts_proposal_from_dispatch_tool(self) -> None:
        preview = _make_proposal_preview()
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [
            _ai_message("Let me check proposals."),
            _tool_message(tool_content),
            _ai_message("Here are the proposals."),
        ]
        result = compose_response_envelope("Here are the proposals.", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 1
        deal = result.AmountIncreaseProposals[0]
        from app.supervisor.types import ProposalItemAmountIncrease

        assert isinstance(deal, ProposalItemAmountIncrease)
        assert deal.item == 1
        assert deal.companyCode == "1000"
        assert deal.companyCodeName == "ACME Corp"
        assert deal.financialTransactionNumber == "FT-001"
        assert deal.percentageRate == "3.50"
        assert deal.amountInTransactionCurrency == "1000000.00"
        assert result.Case == BusinessCase.amount_increase

    def test_multiple_deals_extracted(self) -> None:
        deals = [
            {
                "item": 1,
                "companyCode": "1000",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-001",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-06-30",
                "percentageRate": "3.50",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "3.50",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "500000.00",
                "nominalAmountCurrency": "",
                "increaseAmount": "",
                "paymentDate": "",
            },
            {
                "item": 2,
                "companyCode": "2000",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-002",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-12-31",
                "percentageRate": "4.00",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "4.00",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "750000.00",
                "nominalAmountCurrency": "",
                "increaseAmount": "",
                "paymentDate": "",
            },
        ]
        preview = _make_proposal_preview(deals=deals)
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Proposals found", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 2
        assert result.AmountIncreaseProposals[0].companyCode == "1000"
        assert result.AmountIncreaseProposals[1].companyCode == "2000"

    def test_skips_proposal_when_status_not_success(self) -> None:
        preview = _make_proposal_preview(status="awaiting_input")
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Need more info", messages)
        assert result.AmountIncreaseProposals is None

    def test_extracts_premature_proposals(self) -> None:
        premature_deal = {
            "item": 1,
            "companyCode": "0001",
            "companyCodeName": "Test Corp",
            "financialTransactionNumber": "FT-P01",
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
        preview = json.dumps(
            {
                "status": "success",
                "proposalCase": "premature",
                "proposalDetail": {"prematureDeals": [premature_deal]},
                "message": "",
                "ui_intent": "show_proposals",
            }
        )
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Premature proposal", messages)
        assert result.PrematureProposals is not None
        assert len(result.PrematureProposals) == 1
        assert result.PrematureProposals[0].companyCode == "0001"
        assert result.Case == BusinessCase.premature

    def test_skips_proposal_when_proposal_list_empty(self) -> None:
        preview = _make_proposal_preview(deals=[])
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("No deals", messages)
        assert result.AmountIncreaseProposals is None

    def test_out_of_scope_case_yields_none_business_case(self) -> None:
        preview = _make_proposal_preview(proposal_case="out_of_scope")
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Out of scope", messages)
        assert result.AmountIncreaseProposals is not None
        assert result.Case is None


class TestComposeResponseEnvelopeEdgeCases:
    def test_malformed_outer_json_skipped(self) -> None:
        messages = [_tool_message("not valid json at all")]
        result = compose_response_envelope("Fallback text", messages)
        assert result.Message == "Fallback text"
        assert result.AmountIncreaseProposals is None

    def test_malformed_preview_json_skipped(self) -> None:
        tool_content = json.dumps(
            {
                "dispatch_plan": {"target_agent_name": "proposal"},
                "preview": "not valid json preview",
            }
        )
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Bad preview", messages)
        assert result.AmountIncreaseProposals is None

    def test_missing_preview_key_skipped(self) -> None:
        tool_content = json.dumps({"dispatch_plan": {"target_agent_name": "proposal"}})
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("No preview", messages)
        assert result.AmountIncreaseProposals is None

    def test_last_matching_dispatch_wins(self) -> None:
        first_deals = [
            {
                "item": 1,
                "companyCode": "FIRST",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-OLD",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-06-30",
                "percentageRate": "2.00",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "2.00",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "100000.00",
                "nominalAmountCurrency": "",
                "increaseAmount": "",
                "paymentDate": "",
            },
        ]
        second_deals = [
            {
                "item": 1,
                "companyCode": "SECOND",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-NEW",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-12-31",
                "percentageRate": "3.00",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "3.00",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "200000.00",
                "nominalAmountCurrency": "",
                "increaseAmount": "",
                "paymentDate": "",
            },
        ]
        first_preview = _make_proposal_preview(deals=first_deals)
        second_preview = _make_proposal_preview(deals=second_deals)
        messages = [
            _tool_message(_make_dispatch_tool_content("proposal", first_preview)),
            _ai_message("First result."),
            _tool_message(_make_dispatch_tool_content("proposal", second_preview)),
            _ai_message("Second result."),
        ]
        result = compose_response_envelope("Latest proposals", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 1
        assert result.AmountIncreaseProposals[0].companyCode == "SECOND"

    def test_envelope_is_frozen(self) -> None:
        result = compose_response_envelope("Test", [])
        with pytest.raises(Exception):
            result.Message = "changed"  # type: ignore[misc]


def _tool_message_list_content(content: str) -> object:
    from langchain_core.messages import ToolMessage

    return ToolMessage(
        content=[{"type": "text", "text": content}],
        tool_call_id="tc-list-test",
    )


class TestComposeResponseEnvelopeListContent:
    def test_extracts_proposal_from_list_content(self) -> None:
        preview = _make_proposal_preview()
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [
            _ai_message("Let me check proposals."),
            _tool_message_list_content(tool_content),
            _ai_message("Here are the proposals."),
        ]
        result = compose_response_envelope("Here are the proposals.", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 1
        assert result.AmountIncreaseProposals[0].companyCode == "1000"
        assert result.Case == BusinessCase.amount_increase

    def test_extracts_from_mixed_string_and_list_content(self) -> None:
        preview = _make_proposal_preview()
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [
            _ai_message("Checking."),
            _tool_message("not valid json"),
            _tool_message_list_content(tool_content),
        ]
        result = compose_response_envelope("Proposals found", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 1

    def test_extracts_from_multi_item_list_content(self) -> None:
        preview = _make_proposal_preview()
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [
            _tool_message_list_content(tool_content),
        ]
        # Content is a list with the dispatch JSON in the text field
        result = compose_response_envelope("Found", messages)
        assert result.AmountIncreaseProposals is not None
        assert result.Case == BusinessCase.amount_increase


class TestProposalItemMetadataPropagation:
    def test_increase_amount_propagated_to_proposal_items(self) -> None:
        preview = _make_proposal_preview(
            increase_amount="500000.00", payment_date="2026-04-03"
        )
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Proposals", messages)
        assert result.AmountIncreaseProposals is not None
        for item in result.AmountIncreaseProposals:
            assert item.increaseAmount == "500000.00"
            assert item.paymentDate == "2026-04-03"

    def test_multiple_deals_all_get_metadata(self) -> None:
        deals = [
            {
                "item": 1,
                "companyCode": "1000",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-001",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-06-30",
                "percentageRate": "3.50",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "3.50",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "500000.00",
                "nominalAmountCurrency": "EUR",
                "increaseAmount": "1000000.00",
                "paymentDate": "2026-06-15",
            },
            {
                "item": 2,
                "companyCode": "2000",
                "companyCodeName": "",
                "financialTransactionNumber": "FT-002",
                "counterparty": "",
                "counterpartyName": "",
                "startTerm": "2026-01-01",
                "endTerm": "2026-12-31",
                "percentageRate": "4.00",
                "interestMarkupMarkdownValue": "",
                "interestReference": "",
                "estimatedInterestRate": "4.00",
                "interestCategory": "02",
                "interestCategoryName": "Fixed Rate",
                "amountInTransactionCurrency": "750000.00",
                "nominalAmountCurrency": "EUR",
                "increaseAmount": "1000000.00",
                "paymentDate": "2026-06-15",
            },
        ]
        preview = _make_proposal_preview(
            deals=deals, increase_amount="1000000.00", payment_date="2026-06-15"
        )
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Proposals", messages)
        assert result.AmountIncreaseProposals is not None
        assert len(result.AmountIncreaseProposals) == 2
        for item in result.AmountIncreaseProposals:
            assert item.increaseAmount == "1000000.00"
            assert item.paymentDate == "2026-06-15"


def _make_booking_result_preview(
    *,
    status: str = "success",
    change_case: str = "amount_increase",
    message: str = "Transaction booked successfully.",
    ui_intent: str | None = None,
) -> str:
    resolved_intent = ui_intent
    if resolved_intent is None:
        resolved_intent = (
            "show_change_result" if status in ("success", "error") else "message_only"
        )
    return json.dumps(
        {
            "status": status,
            "changeCase": change_case,
            "confirmForm": None,
            "message": message,
            "ui_intent": resolved_intent,
        }
    )


class TestComposeResponseEnvelopeActionResult:
    def test_booking_success_sets_action_result(self) -> None:
        preview = _make_booking_result_preview(status="success")
        tool_content = _make_dispatch_tool_content("changer", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Booked successfully.", messages)
        assert result.Action is not None
        assert result.Action.value == "success"

    def test_booking_error_sets_action_result(self) -> None:
        preview = _make_booking_result_preview(
            status="error", message="OData POST failed."
        )
        tool_content = _make_dispatch_tool_content("changer", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Booking failed.", messages)
        assert result.Action is not None
        assert result.Action.value == "error"

    def test_proposal_success_does_not_set_action_result(self) -> None:
        preview = _make_proposal_preview()
        tool_content = _make_dispatch_tool_content("proposal", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Here are proposals.", messages)
        assert result.Action is None

    def test_await_confirm_does_not_set_action_result(self) -> None:
        preview = _make_changer_preview(status="await_confirm")
        tool_content = _make_dispatch_tool_content("changer", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Please confirm.", messages)
        assert result.Action is None

    def test_followup_does_not_set_action_result(self) -> None:
        preview = _make_booking_result_preview(status="followup")
        tool_content = _make_dispatch_tool_content("changer", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Cancelled.", messages)
        assert result.Action is None

    def test_awaiting_input_does_not_set_action_result(self) -> None:
        preview = _make_booking_result_preview(status="awaiting_input")
        tool_content = _make_dispatch_tool_content("changer", preview)
        messages = [_tool_message(tool_content)]
        result = compose_response_envelope("Need more info.", messages)
        assert result.Action is None

    def test_no_messages_action_result_is_none(self) -> None:
        result = compose_response_envelope("Hello", [])
        assert result.Action is None


class TestDisplayExclusionRules:
    """Verify last-writer-wins: the last ui_intent in the message list
    determines what the envelope outputs. Only one intent is active at a time.
    """

    def test_m1_proposal_then_confirm_last_is_message_only(self) -> None:
        """M1: proposal(show_proposals) -> changer(message_only) -> empty."""
        proposal_preview = _make_proposal_preview()
        proposal_content = _make_dispatch_tool_content("proposal", proposal_preview)
        confirm_preview = _make_changer_preview(status="await_confirm")
        confirm_content = _make_dispatch_tool_content("changer", confirm_preview)
        messages = [
            _tool_message(proposal_content),
            _ai_message("Found deals, preparing change."),
            _tool_message(confirm_content),
        ]
        result = compose_response_envelope("Please confirm.", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is None

    def test_m2_proposal_then_booking_success_last_is_change_result(self) -> None:
        """M2: proposal(show_proposals) -> changer(show_change_result) -> Action only."""
        proposal_preview = _make_proposal_preview()
        proposal_content = _make_dispatch_tool_content("proposal", proposal_preview)
        booking_preview = _make_booking_result_preview(status="success")
        booking_content = _make_dispatch_tool_content("changer", booking_preview)
        messages = [
            _tool_message(proposal_content),
            _ai_message("Booking now."),
            _tool_message(booking_content),
        ]
        result = compose_response_envelope("Booked.", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is not None
        assert result.Action.value == "success"

    def test_m3_confirm_then_booking_success(self) -> None:
        """M3: changer(message_only) -> changer(show_change_result) -> Action only."""
        confirm_preview = _make_changer_preview(status="await_confirm")
        confirm_content = _make_dispatch_tool_content("changer", confirm_preview)
        booking_preview = _make_booking_result_preview(status="success")
        booking_content = _make_dispatch_tool_content("changer", booking_preview)
        messages = [
            _tool_message(confirm_content),
            _ai_message("User confirmed, booking."),
            _tool_message(booking_content),
        ]
        result = compose_response_envelope("Booked.", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is not None
        assert result.Action.value == "success"

    def test_m4_proposal_then_changer_awaiting_input_last_is_message_only(self) -> None:
        """M4: proposal(show_proposals) -> changer(message_only) -> empty."""
        proposal_preview = _make_proposal_preview()
        proposal_content = _make_dispatch_tool_content("proposal", proposal_preview)
        changer_preview = _make_booking_result_preview(
            status="awaiting_input", ui_intent="message_only"
        )
        changer_content = _make_dispatch_tool_content("changer", changer_preview)
        messages = [
            _tool_message(proposal_content),
            _ai_message("Need more info for change."),
            _tool_message(changer_content),
        ]
        result = compose_response_envelope("Please provide payment date.", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is None

    def test_m5_proposal_then_booking_error_last_is_change_result(self) -> None:
        """M5: proposal(show_proposals) -> changer(show_change_result/error) -> Action only."""
        proposal_preview = _make_proposal_preview()
        proposal_content = _make_dispatch_tool_content("proposal", proposal_preview)
        error_preview = _make_booking_result_preview(status="error")
        error_content = _make_dispatch_tool_content("changer", error_preview)
        messages = [
            _tool_message(proposal_content),
            _ai_message("Booking failed."),
            _tool_message(error_content),
        ]
        result = compose_response_envelope("Booking failed.", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is not None
        assert result.Action.value == "error"

    def test_m6_retry_proposal_preserves_latest_proposals(self) -> None:
        """M6: proposal(message_only) -> proposal(show_proposals) -> PROPOSALS."""
        first_preview = _make_proposal_preview(
            status="awaiting_input", ui_intent="message_only"
        )
        first_content = _make_dispatch_tool_content("proposal", first_preview)
        second_preview = _make_proposal_preview(status="success")
        second_content = _make_dispatch_tool_content("proposal", second_preview)
        messages = [
            _tool_message(first_content),
            _ai_message("Retrying with full info."),
            _tool_message(second_content),
        ]
        result = compose_response_envelope("Here are proposals.", messages)
        assert result.AmountIncreaseProposals is not None
        assert result.Action is None

    def test_m7_proposal_then_changer_followup_last_is_message_only(self) -> None:
        """M7: proposal(show_proposals) -> changer(message_only) -> empty."""
        proposal_preview = _make_proposal_preview()
        proposal_content = _make_dispatch_tool_content("proposal", proposal_preview)
        followup_preview = _make_booking_result_preview(
            status="followup", ui_intent="message_only"
        )
        followup_content = _make_dispatch_tool_content("changer", followup_preview)
        messages = [
            _tool_message(proposal_content),
            _ai_message("Need clarification."),
            _tool_message(followup_content),
        ]
        result = compose_response_envelope("Which deal?", messages)
        assert result.AmountIncreaseProposals is None
        assert result.Action is None
