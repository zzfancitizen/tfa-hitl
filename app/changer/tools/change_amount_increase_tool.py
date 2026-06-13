from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from langchain_core.tools import BaseTool, tool

from app.changer.backend import ChangerBackend
from app.changer.hitl.store import PendingActionStore
from app.changer.hitl.types import HumanActionRequest
from app.guardrails.enforcer import Enforcer

logger = logging.getLogger(__name__)


def create_change_amount_increase_tool(
    backend: ChangerBackend,
    *,
    agent_name: str = "",
    enforcer: Enforcer | None = None,
    pending_action_store: PendingActionStore | None = None,
    context_id_provider: Callable[[], str] | None = None,
) -> BaseTool:
    @tool
    async def change_amount_increase(
        case: str,
        company_code: str,
        financial_transaction_number: str,
        flow_type: str,
        increase_amount: str,
        currency_code: str,
        payment_date: str,
        confirmed: bool = False,
    ) -> str:
        """Prepare an amount increase on a treasury instrument.

        Validates parameters and returns a confirmation form. No OData call is
        made from this LLM-visible tool, even when confirmed=True is supplied.
        """
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "change_amount_increase",
                "tool_input": (
                    f"case={case}, company={company_code}, "
                    f"txn={financial_transaction_number}, confirmed={confirmed}"
                ),
            },
        )
        try:
            mandatory = {
                "case": case,
                "company_code": company_code,
                "financial_transaction_number": financial_transaction_number,
                "flow_type": flow_type,
                "increase_amount": increase_amount,
                "currency_code": currency_code,
                "payment_date": payment_date,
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

            if pending_action_store is None or context_id_provider is None:
                raise ValueError("pending action store unavailable")

            now = datetime.now(UTC)
            pending_action_id = str(uuid4())
            confirmation = {
                "company_code": company_code,
                "financial_transaction_number": financial_transaction_number,
                "increase_amount": increase_amount,
                "currency_code": currency_code,
                "payment_date": payment_date,
                "flow_type": flow_type,
            }
            pending_action_store.create(
                HumanActionRequest(
                    pending_action_id=pending_action_id,
                    context_id=context_id_provider(),
                    agent_name="changer",
                    action_name="change_amount_increase",
                    case="amount_increase",
                    financial_transaction_number=financial_transaction_number,
                    display_summary=(
                        "Increase amount for transaction "
                        f"{financial_transaction_number} by {increase_amount} "
                        f"{currency_code} on {payment_date}."
                    ),
                    action_args={
                        "case": case,
                        "company_code": company_code,
                        "financial_transaction": financial_transaction_number,
                        "flow_type": flow_type,
                        "increase_amount": increase_amount,
                        "currency_code": currency_code,
                        "payment_date": payment_date,
                    },
                    status="pending",
                    created_at=now.isoformat(),
                    updated_at=now.isoformat(),
                    expires_at=(now + timedelta(minutes=30)).isoformat(),
                )
            )
            output = json.dumps(
                {
                    "action": "confirm_required",
                    "pending_action_id": pending_action_id,
                    "case": case,
                    "financial_transaction_number": financial_transaction_number,
                    "confirmation": confirmation,
                    "approval_instruction": (
                        "Ask the user to confirm by explicitly mentioning "
                        "financial transaction number "
                        f"{financial_transaction_number}."
                    ),
                }
            )
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "change_amount_increase",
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
                    "used_tool": "change_amount_increase",
                    "tool_output": str(exc)[:500],
                    "success": False,
                },
            )
            return f"Error: {exc}"

    change_amount_increase.handle_tool_error = True
    return change_amount_increase
