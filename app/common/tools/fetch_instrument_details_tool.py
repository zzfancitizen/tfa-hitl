from __future__ import annotations

import json
import logging

from langchain_core.tools import BaseTool, tool

from app.common.backend import InstrumentReadBackend
from app.guardrails.enforcer import Enforcer

logger = logging.getLogger(__name__)


def create_fetch_instrument_details_tool(
    backend: InstrumentReadBackend,
    *,
    agent_name: str = "",
    enforcer: Enforcer | None = None,
) -> BaseTool:
    @tool
    async def fetch_instrument_details(
        company_code: str,
        financial_transaction: str,
        key_date: str = "",
    ) -> str:
        """Fetch detailed instrument information for a specific financial transaction.

        Use this tool to get full details of a treasury instrument identified
        by company code and transaction number.

        Args:
            company_code: The company code.
            financial_transaction: The financial transaction number.
            key_date: Optional key date in YYYY-MM-DD format. Defaults to today.
                For premature repayment, pass the user's repayment date.
        """
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "fetch_instrument_details",
                "tool_input": f"company={company_code}, filter={financial_transaction}",
            },
        )
        try:
            mandatory = {
                "company_code": company_code,
                "financial_transaction": financial_transaction,
            }
            missing = [name for name, value in mandatory.items() if not value.strip()]
            if missing:
                raise ValueError(
                    f"Missing required parameters: {', '.join(missing)}. "
                    "Ask the user to provide these values."
                )
            if enforcer:
                enforcer.check_company_code(company_code)
            result = await backend.fetch_instrument_details(
                company_code=company_code,
                financial_transaction=financial_transaction,
                key_date=key_date,
            )
        except Exception as exc:
            logger.warning(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "fetch_instrument_details",
                    "tool_output": str(exc)[:500],
                    "success": False,
                },
            )
            return f"Error: {exc}"
        output = json.dumps(result)
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "fetch_instrument_details",
                "tool_output": output[:500],
                "success": True,
            },
        )
        return output

    fetch_instrument_details.handle_tool_error = True
    return fetch_instrument_details
