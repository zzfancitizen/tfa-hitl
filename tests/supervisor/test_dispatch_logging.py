from __future__ import annotations

import unittest

from app.common.types import DispatchPlan
from app.supervisor.dispatch_contract import (
    InProcessDispatchBackend,
)


class DispatchSendLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_send_logged_for_known_target(self) -> None:
        async def fake_agent(
            request: str, context_id: str, case_context: object | None = None
        ) -> str:
            return '{"status": "success"}'

        backend = InProcessDispatchBackend(routes={"proposal": fake_agent})
        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="test",
            normalized_user_request="increase amount",
            context_id="ctx-1",
        )

        with self.assertLogs("app.supervisor.dispatch_contract", level="INFO") as cm:
            await backend.prepare(plan)

        send_records = [r for r in cm.records if r.message == "dispatch.send"]
        self.assertEqual(len(send_records), 1)
        record = send_records[0]
        self.assertEqual(getattr(record, "source_agent", None), "supervisor")
        self.assertEqual(getattr(record, "target_agent", None), "proposal")
        self.assertEqual(getattr(record, "context_id", None), "ctx-1")
        self.assertIn("increase amount", getattr(record, "request", ""))

    async def test_dispatch_receive_logged_for_known_target(self) -> None:
        async def fake_agent(
            request: str, context_id: str, case_context: object | None = None
        ) -> str:
            return '{"status": "success", "data": "result"}'

        backend = InProcessDispatchBackend(routes={"proposal": fake_agent})
        plan = DispatchPlan(
            target_agent_name="proposal",
            reason_for_dispatch="test",
            normalized_user_request="increase amount",
            context_id="ctx-2",
        )

        with self.assertLogs("app.supervisor.dispatch_contract", level="INFO") as cm:
            await backend.prepare(plan)

        receive_records = [r for r in cm.records if r.message == "dispatch.receive"]
        self.assertEqual(len(receive_records), 1)
        record = receive_records[0]
        self.assertEqual(getattr(record, "source_agent", None), "supervisor")
        self.assertEqual(getattr(record, "target_agent", None), "proposal")
        self.assertEqual(getattr(record, "context_id", None), "ctx-2")
        self.assertIn("success", getattr(record, "response", ""))

    async def test_unknown_target_raises_without_dispatch_logs(self) -> None:
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            DispatchPlan(
                target_agent_name="unknown_agent",
                reason_for_dispatch="test",
                normalized_user_request="do something",
                context_id="ctx-3",
            )


if __name__ == "__main__":
    unittest.main()
