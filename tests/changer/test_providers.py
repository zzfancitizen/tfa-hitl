from __future__ import annotations


class TestChangerToolProvider:
    def test_returns_two_tools(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore
        from app.changer.backend import StubChangerBackend
        from app.changer.utils.providers import create_changer_tool_provider

        provider = create_changer_tool_provider(
            StubChangerBackend(),
            pending_action_store=InMemoryPendingActionStore(),
            context_id_provider=lambda: "ctx-1",
        )
        result = provider(agent_name="changer")
        assert len(result) == 2

    def test_tool_names(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore
        from app.changer.backend import StubChangerBackend
        from app.changer.utils.providers import create_changer_tool_provider

        provider = create_changer_tool_provider(
            StubChangerBackend(),
            pending_action_store=InMemoryPendingActionStore(),
            context_id_provider=lambda: "ctx-1",
        )
        tools = provider(agent_name="changer")
        assert [t.name for t in tools] == [
            "change_amount_increase",
            "premature_payment",
        ]

    def test_callable_accepts_agent_name_kwarg(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore
        from app.changer.backend import StubChangerBackend
        from app.changer.utils.providers import create_changer_tool_provider

        provider = create_changer_tool_provider(
            StubChangerBackend(),
            pending_action_store=InMemoryPendingActionStore(),
            context_id_provider=lambda: "ctx-1",
        )
        assert callable(provider)
        result = provider(agent_name="test")
        assert isinstance(result, tuple)

    async def test_provider_tools_share_pending_store_and_context(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.changer.hitl.store import InMemoryPendingActionStore
        from app.changer.utils.providers import create_changer_tool_provider

        store = InMemoryPendingActionStore()
        provider = create_changer_tool_provider(
            StubChangerBackend(),
            pending_action_store=store,
            context_id_provider=lambda: "ctx-provider",
        )
        tools = provider(agent_name="changer")
        amount_tool = next(tool for tool in tools if tool.name == "change_amount_increase")

        await amount_tool.ainvoke(
            {
                "case": "amount_increase",
                "company_code": "1000",
                "financial_transaction_number": "FT-001",
                "flow_type": "2100",
                "increase_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
                "confirmed": False,
            }
        )

        pending = store.list_pending("ctx-provider")
        assert len(pending) == 1
        assert pending[0].financial_transaction_number == "FT-001"
