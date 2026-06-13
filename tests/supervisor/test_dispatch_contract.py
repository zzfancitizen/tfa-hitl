from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

from app.common.types import DispatchPlan  # noqa: E402
from app.supervisor.dispatch_contract import NoopDispatchBackend  # noqa: E402


class DispatchContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_noop_dispatch_backend_returns_preview(self) -> None:
        backend = NoopDispatchBackend()
        preview = await backend.prepare(
            DispatchPlan(
                target_agent_name="proposal",
                reason_for_dispatch="Payment approval request",
                normalized_user_request="Approve payment batch 1001",
                context_id="ctx-55",
            )
        )

        self.assertIn("proposal", preview)
        self.assertIn("Phase 1 keeps this as a supervisor-side preview", preview)

    def test_dispatch_plan_case_context_defaults_to_none(self) -> None:
        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="test",
            normalized_user_request="test",
            context_id="ctx-1",
        )
        self.assertIsNone(plan.case_context)

    def test_dispatch_plan_accepts_case_context(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(
            fields={"company_code": "1000", "case_type": "amount_increase"}
        )
        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="test",
            normalized_user_request="test",
            context_id="ctx-1",
            case_context=ctx,
        )
        self.assertIsNotNone(plan.case_context)
        self.assertEqual(plan.case_context.fields["company_code"], "1000")


if __name__ == "__main__":
    unittest.main()
