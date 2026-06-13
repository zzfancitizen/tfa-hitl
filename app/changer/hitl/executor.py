from __future__ import annotations

from app.changer.backend import ChangerBackend
from app.changer.hitl.store import PendingActionStore
from app.changer.hitl.types import HumanActionRequest


class ApprovedActionExecutor:
    def __init__(self, backend: ChangerBackend, store: PendingActionStore) -> None:
        self._backend = backend
        self._store = store

    async def execute(self, request: HumanActionRequest) -> dict[str, object]:
        if request.status != "approved":
            raise ValueError("pending action is not approved")

        action_args = _require_string_args(request.action_args)
        if request.action_name == "change_amount_increase":
            result = await self._backend.change_amount_increase(**action_args)
        elif request.action_name == "premature_payment":
            if "termination_date" in action_args:
                result = await self._backend.terminate_instrument(**action_args)
            else:
                result = await self._backend.change_amount_decrease(**action_args)
        else:
            raise ValueError(f"unsupported pending action: {request.action_name}")

        executed = self._store.mark_status(
            request.pending_action_id, "executed", expected_status="approved"
        )
        return {
            "action": "executed",
            "pending_action_id": executed.pending_action_id,
            "case": executed.case,
            "financial_transaction_number": executed.financial_transaction_number,
            "result": result,
        }


def _require_string_args(action_args: dict[str, str | bool]) -> dict[str, str]:
    string_args: dict[str, str] = {}
    for key, value in action_args.items():
        if not isinstance(value, str):
            raise ValueError(f"backend argument must be a string: {key}")
        string_args[key] = value
    return string_args

