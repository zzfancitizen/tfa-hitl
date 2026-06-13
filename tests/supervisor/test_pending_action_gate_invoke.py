from __future__ import annotations

import json
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from app.changer.hitl.executor import ApprovedActionExecutor
from app.changer.hitl.store import InMemoryPendingActionStore
from app.changer.hitl.types import HumanActionRequest


class _Backend:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    async def change_amount_increase(self, **kwargs: str) -> dict[str, str]:
        self.calls.append(kwargs)
        return {"status": "201", "message": "created"}


def _pending() -> HumanActionRequest:
    now = datetime.now(UTC)
    return HumanActionRequest.model_validate(
        {
            "pending_action_id": "pending-1",
            "context_id": "ctx-1",
            "agent_name": "changer",
            "action_name": "change_amount_increase",
            "case": "amount_increase",
            "financial_transaction_number": "FT-001",
            "display_summary": "summary",
            "action_args": {
                "case": "amount_increase",
                "company_code": "1000",
                "financial_transaction": "FT-001",
                "flow_type": "2100",
                "increase_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
            },
            "status": "pending",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        }
    )


def _make_agent(store: InMemoryPendingActionStore, backend: _Backend):
    from app.supervisor.agent import SupervisorAgent

    graph = MagicMock()
    graph.ainvoke = AsyncMock(return_value={"messages": [MagicMock(content="graph")]})

    with patch.object(SupervisorAgent, "__init__", lambda self, **kw: None):
        agent = SupervisorAgent()
        agent._context_id = ContextVar("test_context_id", default="")
        agent._llm_call_count_var = ContextVar("llm_count", default=0)
        agent._tool_call_count_var = ContextVar("tool_count", default=0)
        agent._pending_action_store = store
        agent._approved_action_executor = ApprovedActionExecutor(backend, store)
        agent.graph = graph
        agent.llm = None

    def _get_limits() -> object:
        limits = MagicMock()
        limits.graph_recursion_limit = 25
        return limits

    agent._get_limits = _get_limits
    return agent


def test_generic_approval_returns_await_confirm_without_graph_or_backend() -> None:
    store = InMemoryPendingActionStore()
    store.create(_pending())
    backend = _Backend()
    agent = _make_agent(store, backend)

    result = agent.invoke("yes", "ctx-1")

    assert result.status == "await_confirm"
    assert backend.calls == []
    assert agent.graph.ainvoke.await_count == 0
    envelope = json.loads(result.message)
    assert "financial transaction number" in envelope["Message"]


def test_transaction_approval_executes_pending_action_without_graph() -> None:
    store = InMemoryPendingActionStore()
    store.create(_pending())
    backend = _Backend()
    agent = _make_agent(store, backend)

    result = agent.invoke("Approve FT-001", "ctx-1")

    assert result.status == "completed"
    assert len(backend.calls) == 1
    assert agent.graph.ainvoke.await_count == 0
    assert store.get("pending-1").status == "executed"

