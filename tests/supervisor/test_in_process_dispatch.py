from __future__ import annotations

import unittest
from unittest.mock import AsyncMock

from app.common.types import CaseContext, DispatchPlan
from app.supervisor.dispatch_contract import InProcessDispatchBackend


def _make_plan(target: str, *, case_context: CaseContext | None = None) -> DispatchPlan:
    return DispatchPlan(
        target_agent_name=target,
        reason_for_dispatch="Test reason",
        normalized_user_request="Test request",
        context_id="ctx-test",
        case_context=case_context,
    )


class InProcessDispatchBackendTests(unittest.IsolatedAsyncioTestCase):
    async def test_known_target_calls_registered_callable(self) -> None:
        mock_run = AsyncMock(return_value="Proposal result from agent.")
        backend = InProcessDispatchBackend(routes={"proposal": mock_run})

        result = await backend.prepare(_make_plan("proposal"))

        mock_run.assert_called_once_with("Test request", "ctx-test", None)
        self.assertIn("Proposal result from agent.", result)

    async def test_unknown_target_raises_value_error(self) -> None:
        from pydantic import ValidationError

        backend = InProcessDispatchBackend(routes={})

        with self.assertRaises(ValidationError):
            _make_plan("unknown_agent")

    async def test_unknown_target_error_lists_available_routes(self) -> None:
        from pydantic import ValidationError

        with self.assertRaises(ValidationError) as ctx:
            _make_plan("cash_position_agent")

        self.assertIn("proposal", str(ctx.exception))
        self.assertIn("changer", str(ctx.exception))

    async def test_registered_callable_receives_request_context_and_case(self) -> None:
        mock_run = AsyncMock(return_value="Result.")
        backend = InProcessDispatchBackend(routes={"proposal": mock_run})
        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="FX hedging",
            normalized_user_request="Hedge EUR/USD",
            context_id="ctx-xyz",
        )

        await backend.prepare(plan)

        mock_run.assert_called_once_with("Hedge EUR/USD", "ctx-xyz", None)

    async def test_dispatch_passes_case_context_to_callable(self) -> None:
        mock_run = AsyncMock(return_value="Result with context.")
        backend = InProcessDispatchBackend(routes={"proposal": mock_run})
        ctx = CaseContext(
            fields={"company_code": "1000", "increase_amount": "500000.00"}
        )
        plan = _make_plan("proposal", case_context=ctx)

        result = await backend.prepare(plan)

        mock_run.assert_called_once_with("Test request", "ctx-test", ctx)
        self.assertIn("Result with context.", result)

    async def test_dispatch_without_case_context_passes_none(self) -> None:
        mock_run = AsyncMock(return_value="No context result.")
        backend = InProcessDispatchBackend(routes={"proposal": mock_run})
        plan = _make_plan("proposal")

        await backend.prepare(plan)

        _, _, case_ctx = mock_run.call_args[0]
        self.assertIsNone(case_ctx)

    async def test_multiple_routes_dispatch_to_correct_one(self) -> None:
        proposal_run = AsyncMock(return_value="Proposal.")
        changer_run = AsyncMock(return_value="Change result.")
        backend = InProcessDispatchBackend(
            routes={
                "proposal": proposal_run,
                "changer": changer_run,
            }
        )

        await backend.prepare(_make_plan("proposal"))
        await backend.prepare(_make_plan("changer"))

        proposal_run.assert_called_once()
        changer_run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
