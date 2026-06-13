from __future__ import annotations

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
        return {"status": "201"}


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

    async def _fake_astream_events(inputs: object, config: object, version: str = "v2"):
        yield {"event": "on_chat_model_end", "data": {"output": MagicMock(content="graph")}}

    graph = MagicMock()
    graph.aget_state = AsyncMock(return_value=MagicMock(values={"messages": []}))
    graph.astream_events = _fake_astream_events

    with patch.object(SupervisorAgent, "__init__", lambda self, **kw: None):
        agent = SupervisorAgent()
        agent._case_context_store = MagicMock()
        agent._case_context_store.evict = MagicMock(return_value=0)
        agent._cleanup_active_dispatches = MagicMock()
        agent._checkpoint_eviction = MagicMock()
        agent._checkpoint_eviction.evict = MagicMock(return_value=0)
        agent._tool_node = MagicMock()
        agent._tool_node.reset_budget = MagicMock()
        agent._checkpointer = MagicMock()
        agent._checkpointer.flush = AsyncMock()
        agent._context_id = ContextVar("test_stream_context_id", default="")
        agent._llm_call_count_var = ContextVar("stream_llm_count", default=0)
        agent._tool_call_count_var = ContextVar("stream_tool_count", default=0)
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


async def test_stream_generic_approval_returns_await_confirm_without_backend() -> None:
    store = InMemoryPendingActionStore()
    store.create(_pending())
    backend = _Backend()
    agent = _make_agent(store, backend)

    events = []
    async for event in agent.stream("yes", "ctx-1"):
        events.append(event)

    assert events[-1]["status"] == "await_confirm"
    assert backend.calls == []


async def test_stream_transaction_approval_executes_without_graph_events() -> None:
    store = InMemoryPendingActionStore()
    store.create(_pending())
    backend = _Backend()
    agent = _make_agent(store, backend)

    events = []
    async for event in agent.stream("Approve FT-001", "ctx-1"):
        events.append(event)

    assert events[-1]["status"] == "completed"
    assert len(backend.calls) == 1
    assert store.get("pending-1").status == "executed"

