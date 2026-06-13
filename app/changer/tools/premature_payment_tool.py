from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from langchain_core.tools import BaseTool, tool

from app.changer.backend import ChangerBackend
from app.changer.hitl.store import PendingActionStore
from app.changer.hitl.types import HumanActionRequest
from app.guardrails.enforcer import Enforcer

logger = logging.getLogger(__name__)


def _determine_premature_case(
    repayment_amount: str,
    payment_amount: str,
    *,
    terminate: bool = False,
) -> tuple[str, str]:
    """Compare amounts and return (sub-case, remaining_amount).

    Returns ("invalid", "") when amounts are not valid numbers.
    Defaults to "repayment" for all valid amounts.
    When terminate=True and repayment >= payment, returns "termination".
    """
    try:
        repayment = Decimal(repayment_amount.strip())
        payment = Decimal(payment_amount.strip())
    except InvalidOperation:
        return ("invalid", "")
    if repayment >= payment and terminate:
        remaining = repayment - payment
        remaining_str = str(remaining) if remaining > 0 else ""
        return ("termination", remaining_str)
    if repayment > payment:
        remaining = repayment - payment
        return ("repayment", str(remaining))
    return ("repayment", "")


def create_premature_payment_tool(
    backend: ChangerBackend,
    *,
    agent_name: str = "",
    enforcer: Enforcer | None = None,
    pending_action_store: PendingActionStore | None = None,
    context_id_provider: Callable[[], str] | None = None,
) -> BaseTool:
    @tool
    async def premature_payment(
        case: str,
        company_code: str,
        financial_transaction_number: str,
        repayment_amount: str,
        payment_amount: str,
        currency_code: str,
        repayment_date: str,
        decrease_flow_type: str = "",
        terminate: bool = False,
        termination_date: str = "",
    ) -> str:
        """Prepare a premature repayment on an existing interest rate instrument.

        Defaults to repayment (amount decrease). Set terminate=True to terminate
        the instrument instead (only when repayment_amount >= payment_amount).
        This LLM-visible tool never executes the backend write directly.

        When terminate=False (default), decrease_flow_type is required.
        When terminate=True, termination_date is required (user-supplied;
        never default — it identifies the date V4 ``action_Terminate`` records
        as the official termination date).
        When terminate=True and repayment > payment, remaining_amount is reported.

        Args:
            case: Change case — must be 'premature'.
            company_code: SAP company code (e.g. '1000').
            financial_transaction_number: SAP financial transaction ID.
            repayment_amount: Amount to repay (from user input).
            payment_amount: Current outstanding amount of the instrument
                (read from V4 `_MainFlow` nav property `FinTransFlowPaytAmt`
                via mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details
                — do NOT ask the user).
            currency_code: ISO 4217 currency code
                (read from V4 `_MainFlow` nav property `FinTransFlowPaytAmtCrcy`
                — do NOT ask the user).
            repayment_date: Repayment date in YYYY-MM-DD format (from user input).
            decrease_flow_type: Flow type for repayment cash flow — required when
                terminate=False. Must be provided by the user.
            terminate: True to terminate the instrument, False (default) for
                amount decrease.
            termination_date: Termination date in YYYY-MM-DD format — required
                when terminate=True. MUST be supplied by the user; never default.
        """
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "premature_payment",
                "tool_input": (
                    f"case={case}, company={company_code}, "
                    f"txn={financial_transaction_number}, terminate={terminate}"
                ),
            },
        )
        try:
            mandatory = {
                "company_code": company_code,
                "financial_transaction_number": financial_transaction_number,
                "repayment_amount": repayment_amount,
                "payment_amount": payment_amount,
                "currency_code": currency_code,
                "repayment_date": repayment_date,
            }
            missing = [name for name, value in mandatory.items() if not value.strip()]
            if missing:
                raise ValueError(
                    f"Missing required parameters: {', '.join(missing)}. "
                    "Ask the user to provide these values."
                )

            if enforcer:
                enforcer.check_case(case)
                enforcer.check_company_code(company_code)

            premature_case, remaining_amount = _determine_premature_case(
                repayment_amount.strip(), payment_amount.strip(), terminate=terminate
            )
            if premature_case == "invalid":
                raise ValueError(
                    "invalid amounts — repayment_amount and payment_amount "
                    "must be valid numbers."
                )

            if premature_case == "repayment" and not decrease_flow_type.strip():
                raise ValueError(
                    "missing required parameter: decrease_flow_type — "
                    "required for repayment (amount decrease). "
                    "Please ask the user to provide the decrease flow type."
                )

            if premature_case == "termination" and not termination_date.strip():
                raise ValueError(
                    "missing required parameter: termination_date — "
                    "required for termination. Per business rule the user MUST "
                    "supply the termination date; never default."
                )

            if pending_action_store is None or context_id_provider is None:
                raise ValueError("pending action store unavailable")

            if premature_case == "termination":
                action_args = {
                    "case": case,
                    "company_code": company_code.strip(),
                    "financial_transaction": financial_transaction_number.strip(),
                    "termination_date": termination_date.strip(),
                }
            else:
                # Cap decrease at payment_amount when repayment exceeds balance
                repayment_dec = Decimal(repayment_amount.strip())
                payment_dec = Decimal(payment_amount.strip())
                capped_decrease_amount = (
                    payment_amount.strip()
                    if repayment_dec > payment_dec
                    else repayment_amount.strip()
                )
                action_args = {
                    "case": case,
                    "company_code": company_code.strip(),
                    "financial_transaction": financial_transaction_number.strip(),
                    "flow_type": decrease_flow_type.strip(),
                    "decrease_amount": capped_decrease_amount,
                    "currency_code": currency_code.strip(),
                    "payment_date": repayment_date.strip(),
                }

            now = datetime.now(UTC)
            pending_action_id = str(uuid4())
            pending_action_store.create(
                HumanActionRequest(
                    pending_action_id=pending_action_id,
                    context_id=context_id_provider(),
                    agent_name="changer",
                    action_name="premature_payment",
                    case="premature",
                    financial_transaction_number=financial_transaction_number.strip(),
                    display_summary=(
                        "Prepare premature "
                        f"{premature_case} for transaction "
                        f"{financial_transaction_number.strip()}."
                    ),
                    action_args=action_args,
                    status="pending",
                    created_at=now.isoformat(),
                    updated_at=now.isoformat(),
                    expires_at=(now + timedelta(minutes=30)).isoformat(),
                )
            )

            output_payload: dict[str, object] = {
                "action": "confirm_required",
                "pending_action_id": pending_action_id,
                "case": case,
                "financial_transaction_number": financial_transaction_number.strip(),
                "premature_case": premature_case,
                "confirmation": {
                    "company_code": company_code.strip(),
                    "financial_transaction_number": financial_transaction_number.strip(),
                    "repayment_amount": repayment_amount.strip(),
                    "payment_amount": payment_amount.strip(),
                    "currency_code": currency_code.strip(),
                    "repayment_date": repayment_date.strip(),
                    "decrease_flow_type": decrease_flow_type.strip(),
                    "terminate": terminate,
                    "termination_date": termination_date.strip(),
                },
                "approval_instruction": (
                    "Ask the user to confirm by explicitly mentioning "
                    "financial transaction number "
                    f"{financial_transaction_number.strip()}."
                ),
            }
            if remaining_amount:
                output_payload["remaining_amount"] = remaining_amount

            output = json.dumps(output_payload)
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "premature_payment",
                    "tool_output": output[:500],
                    "success": True,
                },
            )
            return output

        except Exception as exc:
            logger.warning(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "premature_payment",
                    "tool_output": str(exc)[:500],
                    "success": False,
                },
            )
            return f"Error: {exc}"

    premature_payment.handle_tool_error = True
    return premature_payment
