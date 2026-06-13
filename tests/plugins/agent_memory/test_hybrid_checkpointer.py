from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _make_client(
    *,
    chat_history: list[dict[str, str]] | None = None,
    session_metadata: dict | None = None,
    session_info: dict | None = None,
) -> MagicMock:
    client = MagicMock()
    client.get_or_create_session = AsyncMock(return_value="session-123")
    client.get_chat_history = AsyncMock(return_value=chat_history or [])
    client.get_session = AsyncMock(
        return_value=session_info
        or {
            "metadata": json.dumps(session_metadata or {}),
            "updatedAt": "2099-01-01T00:00:00.000Z",
        }
    )
    client.add_chat_messages = AsyncMock(
        return_value={"success": True, "createdCount": 1}
    )
    client.update_session = AsyncMock(return_value={})
    return client


class TestHybridCheckpointerFirstLoad:
    def test_loads_history_from_agent_memory_on_first_access(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "Hello"},
                {"role": "ai", "content": "Hi there"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is not None
        messages = result.checkpoint["channel_values"]["messages"]
        assert len(messages) == 2
        assert isinstance(messages[0], HumanMessage)
        assert isinstance(messages[1], AIMessage)

    def test_returns_none_for_empty_history(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is None

    def test_filters_out_tool_messages_on_load(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "Do something"},
                {
                    "role": "ai",
                    "content": "[tool call]",
                    "toolCalls": '[{"name":"t","args":{},"id":"tc1","type":"tool_call"}]',
                },
                {
                    "role": "tool",
                    "content": "result",
                    "toolName": "t",
                    "toolCalls": '{"tool_call_id":"tc1"}',
                },
                {"role": "ai", "content": "Done"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is not None
        messages = result.checkpoint["channel_values"]["messages"]
        assert len(messages) == 2
        assert isinstance(messages[0], HumanMessage)
        assert messages[0].content == "Do something"
        assert isinstance(messages[1], AIMessage)
        assert messages[1].content == "Done"


class TestHybridCheckpointerIntraTurn:
    def test_subsequent_aget_tuple_in_same_turn_returns_cached(self) -> None:
        """Intra-turn contract (Bug #11 fix).

        ``aget_tuple`` may be called multiple times per turn (e.g. supervisor
        calls graph.aget_state() once before astream and once after to
        compute new_messages). The second call must NOT re-read Agent
        Memory — doing so would overwrite ``_cached_messages`` /
        ``_initial_message_count`` and silently discard messages
        accumulated via aput between the two aget_tuple calls.

        Cross-turn reload (so a pod observes other pods' writes) is
        enforced by ``_flush_thread`` clearing the cache at turn end —
        see ``TestHybridCheckpointerMultiPodCacheInvalidation``.
        """
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "Hello"},
                {"role": "ai", "content": "Hi"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        asyncio.run(cp.aget_tuple(config))
        client.get_chat_history.reset_mock()

        result = asyncio.run(cp.aget_tuple(config))

        client.get_chat_history.assert_not_called()
        assert result is not None

    def test_aput_does_not_call_agent_memory(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        checkpoint = {
            "v": 1,
            "id": "cp-1",
            "ts": "",
            "channel_values": {"messages": [HumanMessage(content="test")]},
            "channel_versions": {},
            "versions_seen": {},
        }

        asyncio.run(cp.aput(config, checkpoint, {"source": "loop", "step": 1}))

        client.add_chat_messages.assert_not_called()


class TestHybridCheckpointerFlush:
    def test_flush_persists_only_human_and_final_ai(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        asyncio.run(cp.aget_tuple(config))

        messages = [
            HumanMessage(content="increase amount"),
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "fetch", "args": {}, "id": "tc1", "type": "tool_call"}
                ],
            ),
            ToolMessage(content="data", tool_call_id="tc1"),
            AIMessage(content="Here is the confirmation summary."),
        ]
        checkpoint = {
            "v": 1,
            "id": "cp-1",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 4},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, checkpoint, {"source": "loop", "step": 4}))

        asyncio.run(cp.flush("t1"))

        # Bug #12 fix: each visible message gets its own add_chat_messages call
        # so backend stamps distinct createdAt per message.
        assert client.add_chat_messages.call_count == 2
        saved_messages = [
            chunk
            for call in client.add_chat_messages.call_args_list
            for chunk in call[0][1]
        ]
        roles = [m["role"] for m in saved_messages]
        assert "human" in roles
        assert "ai" in roles
        assert "tool" not in roles
        assert len(saved_messages) == 2

    def test_flush_skips_ai_with_tool_calls(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t1"}}

        asyncio.run(cp.aget_tuple(config))

        messages = [
            HumanMessage(content="query"),
            AIMessage(
                content="calling tool",
                tool_calls=[
                    {"name": "x", "args": {}, "id": "tc1", "type": "tool_call"}
                ],
            ),
            ToolMessage(content="result", tool_call_id="tc1"),
            AIMessage(content="final answer"),
        ]
        checkpoint = {
            "v": 1,
            "id": "cp-2",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 4},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, checkpoint, {"source": "loop", "step": 4}))
        asyncio.run(cp.flush("t1"))

        saved = [
            chunk
            for call in client.add_chat_messages.call_args_list
            for chunk in call[0][1]
        ]
        assert all(
            m.get("toolCalls") is None or m.get("toolCalls") == "" for m in saved
        )

    def test_flush_does_nothing_when_no_new_messages(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")

        asyncio.run(cp.flush("t1"))

        client.add_chat_messages.assert_not_called()


class TestHybridCheckpointerSecondAgetTuple:
    """Bug #11 regression: supervisor agent calls graph.aget_state() twice
    per turn (once before astream to compute prior_count, once after to
    compute new_messages). Each aget_state internally calls aget_tuple.

    A naive implementation re-reads chat_history from Agent Memory on
    every aget_tuple and overwrites _cached_messages / _initial_message_count,
    which destroys the in-memory accumulation from intra-turn aput calls.
    The result is flush() computes new_messages == [] and silently no-ops,
    so this turn's HumanMessage + final AIMessage are never persisted.

    The contract: a second aget_tuple within the same turn must NOT discard
    messages already accumulated via aput.
    """

    def test_second_aget_tuple_preserves_intra_turn_aput(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        prior_history = [
            {
                "id": "m1",
                "role": "human",
                "content": "prior turn human",
                "toolCalls": None,
                "toolName": None,
                "createdAt": "2026-05-27T00:00:00Z",
            },
            {
                "id": "m2",
                "role": "ai",
                "content": "prior turn ai reply",
                "toolCalls": None,
                "toolName": None,
                "createdAt": "2026-05-27T00:00:01Z",
            },
        ]
        client = _make_client(chat_history=prior_history)
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug11"}}

        # Supervisor.stream() L462: first aget_state → first aget_tuple
        first = asyncio.run(cp.aget_tuple(config))
        assert first is not None

        # graph.astream() runs nodes which call aput cumulatively.
        # Simulate user input + tool_call AI + tool result + final AI.
        cumulative = [
            HumanMessage(content="prior turn human"),
            AIMessage(content="prior turn ai reply"),
            HumanMessage(content="this turn user input"),
            AIMessage(
                content="",
                tool_calls=[{"name": "f", "args": {}, "id": "c1", "type": "tool_call"}],
            ),
            ToolMessage(content="tool out", tool_call_id="c1"),
            AIMessage(content="this turn final ai reply"),
        ]
        ckpt = {
            "v": 1,
            "id": "cp-mid",
            "ts": "",
            "channel_values": {"messages": cumulative},
            "channel_versions": {"messages": 6},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, ckpt, {"source": "loop", "step": 6}))

        # Supervisor.stream() L531: second aget_state → second aget_tuple
        second = asyncio.run(cp.aget_tuple(config))
        assert second is not None

        # Supervisor's finally: flush(context_id)
        asyncio.run(cp.flush("t-bug11"))

        # CONTRACT: this turn's new HumanMessage + final AIMessage must persist.
        # Bug #12 fix: each persists in its own add_chat_messages call.
        assert client.add_chat_messages.call_count == 2
        saved = [
            chunk
            for call in client.add_chat_messages.call_args_list
            for chunk in call[0][1]
        ]
        contents = [m.get("content", "") for m in saved]
        assert any("this turn user input" in c for c in contents), (
            f"new HumanMessage missing from flush. Saved: {contents}"
        )
        assert any("this turn final ai reply" in c for c in contents), (
            f"new final AIMessage missing from flush. Saved: {contents}"
        )


class TestHybridCheckpointerTTL:
    def test_expired_session_returns_none(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[{"role": "human", "content": "old"}],
            session_info={
                "metadata": "{}",
                "updatedAt": "2020-01-01T00:00:00.000Z",
            },
        )
        cp = HybridCheckpointer(
            client, agent_id="a1", invoker_id="i1", ttl_seconds=3600.0
        )
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is None

    def test_fresh_session_loads_normally(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[{"role": "human", "content": "recent"}],
            session_info={
                "metadata": "{}",
                "updatedAt": "2099-01-01T00:00:00.000Z",
            },
        )
        cp = HybridCheckpointer(
            client, agent_id="a1", invoker_id="i1", ttl_seconds=3600.0
        )
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is not None


class TestHybridCheckpointerHistoryLimit:
    def test_limits_loaded_messages(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        history = [
            {"role": "human" if i % 2 == 0 else "ai", "content": f"msg-{i}"}
            for i in range(100)
        ]
        client = _make_client(chat_history=history)
        cp = HybridCheckpointer(
            client, agent_id="a1", invoker_id="i1", max_history_messages=10
        )
        config = {"configurable": {"thread_id": "t1"}}

        result = asyncio.run(cp.aget_tuple(config))

        assert result is not None
        messages = result.checkpoint["channel_values"]["messages"]
        assert len(messages) <= 10


class TestHybridCheckpointerMultiPodCacheInvalidation:
    """Regression tests for P0 multi-pod cache invalidation bug.

    BUG #1: ``_seeded_threads`` was a permanent flag — once a thread_id had
    been seen on a pod, ``aget_tuple`` short-circuited to the in-memory cache
    forever, never reloading from Agent Memory. Multi-pod deployments
    therefore could not see writes made by other pods on the same thread.

    BUG #2: ``_cached_messages`` was never invalidated at the turn boundary.
    Even after ``flush`` succeeded, subsequent ``aget_tuple`` calls returned
    stale cached data instead of refetching ground truth from Agent Memory.
    """

    def test_aget_tuple_reloads_after_external_write_to_same_thread(self) -> None:
        """Test A — BUG #1 regression.

        After an empty initial load, an external pod writes to the same
        thread. The next aget_tuple on this pod must reload from Agent
        Memory rather than returning ``None`` from a stale fast-path.
        """
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "X"}}

        first = asyncio.run(cp.aget_tuple(config))
        assert first is None

        client.get_chat_history = AsyncMock(
            return_value=[
                {"role": "human", "content": "external write"},
                {"role": "ai", "content": "external response"},
            ]
        )

        second = asyncio.run(cp.aget_tuple(config))

        assert second is not None
        messages = second.checkpoint["channel_values"]["messages"]
        assert len(messages) == 2
        assert isinstance(messages[0], HumanMessage)
        assert messages[0].content == "external write"

    def test_flush_clears_cache_so_next_aget_reloads_remote(self) -> None:
        """Test B — BUG #2 regression.

        After a successful flush, the in-memory cache for that thread must
        be cleared so the next aget_tuple call refetches from Agent Memory
        and picks up writes made by other pods after the flush.
        """
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "q1"},
                {"role": "ai", "content": "a1"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "X"}}

        asyncio.run(cp.aget_tuple(config))

        checkpoint = {
            "v": 1,
            "id": "cp-1",
            "ts": "",
            "channel_values": {
                "messages": [
                    HumanMessage(content="q1"),
                    AIMessage(content="a1"),
                    HumanMessage(content="q2"),
                    AIMessage(content="a2"),
                ]
            },
            "channel_versions": {"messages": 4},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, checkpoint, {"source": "loop", "step": 4}))
        asyncio.run(cp.flush("X"))

        client.get_chat_history = AsyncMock(
            return_value=[
                {"role": "human", "content": "q1"},
                {"role": "ai", "content": "a1"},
                {"role": "human", "content": "q2"},
                {"role": "ai", "content": "a2"},
                {"role": "ai", "content": "ext-a3"},
            ]
        )

        next_turn = asyncio.run(cp.aget_tuple(config))

        assert next_turn is not None
        contents = [
            m.content for m in next_turn.checkpoint["channel_values"]["messages"]
        ]
        assert "ext-a3" in contents

    def test_multi_pod_thread_sees_other_pod_writes(self) -> None:
        """Test D — multi-pod simulation.

        Two HybridCheckpointer instances share one stub client (each instance
        models a separate pod). Pod A writes; pod B must observe; pod B
        writes; pod A must then observe.
        """
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        chat_history: list[dict[str, str]] = []

        def _shared_get_chat_history(*_a, **_kw) -> list[dict[str, str]]:
            return list(chat_history)

        def _shared_add_chat_messages(_session_id, msgs, *_a, **_kw) -> dict:
            chat_history.extend(msgs)
            return {"success": True, "createdCount": len(msgs)}

        shared = MagicMock()
        shared.get_or_create_session = AsyncMock(return_value="session-X")
        shared.get_chat_history = AsyncMock(side_effect=_shared_get_chat_history)
        shared.get_session = AsyncMock(
            return_value={
                "metadata": "{}",
                "updatedAt": "2099-01-01T00:00:00.000Z",
            }
        )
        shared.add_chat_messages = AsyncMock(side_effect=_shared_add_chat_messages)
        shared.update_session = AsyncMock(return_value={})

        pod_a = HybridCheckpointer(shared, agent_id="a1", invoker_id="i1")
        pod_b = HybridCheckpointer(shared, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "X"}}

        asyncio.run(pod_a.aget_tuple(config))
        cp_a1 = {
            "v": 1,
            "id": "cp-a-1",
            "ts": "",
            "channel_values": {
                "messages": [
                    HumanMessage(content="q1"),
                    AIMessage(content="a1"),
                ]
            },
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }
        asyncio.run(pod_a.aput(config, cp_a1, {"source": "loop", "step": 2}))
        asyncio.run(pod_a.flush("X"))

        pod_b_first = asyncio.run(pod_b.aget_tuple(config))
        assert pod_b_first is not None
        assert len(pod_b_first.checkpoint["channel_values"]["messages"]) == 2

        cp_b1 = {
            "v": 1,
            "id": "cp-b-1",
            "ts": "",
            "channel_values": {
                "messages": [
                    HumanMessage(content="q1"),
                    AIMessage(content="a1"),
                    HumanMessage(content="q2"),
                    AIMessage(content="a2"),
                ]
            },
            "channel_versions": {"messages": 4},
            "versions_seen": {},
        }
        asyncio.run(pod_b.aput(config, cp_b1, {"source": "loop", "step": 4}))
        asyncio.run(pod_b.flush("X"))

        pod_a_second = asyncio.run(pod_a.aget_tuple(config))
        assert pod_a_second is not None
        contents = [
            m.content for m in pod_a_second.checkpoint["channel_values"]["messages"]
        ]
        assert "q2" in contents
        assert "a2" in contents


class TestHybridCheckpointerFlushOrdering:
    """Bug #12 regression: HybridCheckpointer must split user-visible
    messages into one add_chat_messages HTTP call per message so the
    backend stamps distinct createdAt timestamps. A single batched call
    causes same-createdAt rows that get_chat_history?$orderby=createdAt
    asc returns in random GUID-id order, breaking dialogue causality.
    """

    def test_flush_writes_each_visible_message_in_its_own_call(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug12-A"}}

        asyncio.run(cp.aget_tuple(config))

        messages = [
            HumanMessage(content="user question"),
            AIMessage(content="ai reply"),
        ]
        ckpt = {
            "v": 1,
            "id": "cp-A",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, ckpt, {"source": "loop", "step": 2}))
        asyncio.run(cp.flush("t-bug12-A"))

        assert client.add_chat_messages.call_count == 2

        first_call_payload = client.add_chat_messages.call_args_list[0][0][1]
        second_call_payload = client.add_chat_messages.call_args_list[1][0][1]
        assert len(first_call_payload) == 1
        assert first_call_payload[0]["role"] == "human"
        assert first_call_payload[0]["content"] == "user question"
        assert len(second_call_payload) == 1
        assert second_call_payload[0]["role"] == "ai"
        assert second_call_payload[0]["content"] == "ai reply"

    def test_flush_per_message_call_each_with_correct_chunks(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug12-B"}}

        asyncio.run(cp.aget_tuple(config))

        long_content = "x" * 7000
        messages = [
            HumanMessage(content="short user input"),
            AIMessage(content=long_content),
        ]
        ckpt = {
            "v": 1,
            "id": "cp-B",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, ckpt, {"source": "loop", "step": 2}))
        asyncio.run(cp.flush("t-bug12-B"))

        assert client.add_chat_messages.call_count == 2

        first_call_payload = client.add_chat_messages.call_args_list[0][0][1]
        second_call_payload = client.add_chat_messages.call_args_list[1][0][1]
        assert len(first_call_payload) == 1
        assert first_call_payload[0]["role"] == "human"
        assert len(second_call_payload) >= 2
        assert all(m["role"] == "ai" for m in second_call_payload)

    def test_flush_stops_on_failure_partial_write_prevented(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])

        call_count = {"n": 0}

        async def add_messages_side_effect(
            session_id: str, messages: list[dict]
        ) -> dict:
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("simulated backend failure")
            return {"success": True, "createdCount": len(messages)}

        client.add_chat_messages = AsyncMock(side_effect=add_messages_side_effect)

        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug12-C"}}

        asyncio.run(cp.aget_tuple(config))

        messages = [
            HumanMessage(content="u1"),
            AIMessage(content="a1"),
            HumanMessage(content="u2"),
        ]
        ckpt = {
            "v": 1,
            "id": "cp-C",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 3},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, ckpt, {"source": "loop", "step": 3}))
        asyncio.run(cp.flush("t-bug12-C"))

        assert client.add_chat_messages.call_count == 2

        # State cleanup invariant preserved: caches popped on failure
        assert "t-bug12-C" not in cp._cached_messages
        assert "t-bug12-C" not in cp._initial_message_count
        assert "t-bug12-C" not in cp._session_ids

    def test_flush_logs_persisted_count_matches_messages_not_chunks(
        self, caplog
    ) -> None:
        import logging

        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(chat_history=[])
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug12-D"}}

        asyncio.run(cp.aget_tuple(config))

        long_content = "y" * 12000
        messages = [
            HumanMessage(content="short"),
            AIMessage(content=long_content),
        ]
        ckpt = {
            "v": 1,
            "id": "cp-D",
            "ts": "",
            "channel_values": {"messages": messages},
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, ckpt, {"source": "loop", "step": 2}))

        with caplog.at_level(
            logging.INFO, logger="app.plugins.agent_memory.hybrid_checkpointer"
        ):
            asyncio.run(cp.flush("t-bug12-D"))

        flushed_records = [
            r for r in caplog.records if "hybrid_checkpointer.flushed" in r.getMessage()
        ]
        assert len(flushed_records) == 1
        assert getattr(flushed_records[0], "persisted_count", None) == 2


class TestHybridCheckpointerCrossTurnAput:
    """Bug #13 regression: across turn boundaries, LangGraph calls aput before
    aget_tuple to restore the messages channel from prior checkpoint metadata.
    aput populates _cached_messages but does NOT populate _session_ids.

    Bug #11 fix's aget_tuple short-circuit checked only _cached_messages
    presence, so the next aget_tuple returned the cached state without
    repopulating _session_ids. End-of-turn flush then silent-returned at
    "if not session_id: return" and the turn's new messages were never
    persisted to Agent Memory.

    The contract this test pins: aget_tuple must short-circuit only when
    BOTH _cached_messages AND _session_ids are populated. If only
    _cached_messages is populated (cross-turn aput case), it must fall
    through to the load path so _session_ids gets repopulated.
    """

    def test_aput_then_aget_tuple_does_not_short_circuit_when_session_ids_empty(
        self,
    ) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "T1 user"},
                {"role": "ai", "content": "T1 reply"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug13"}}

        restored_checkpoint = {
            "v": 1,
            "id": "cp-restored",
            "ts": "",
            "channel_values": {
                "messages": [
                    HumanMessage(content="T1 user"),
                    AIMessage(content="T1 reply"),
                ]
            },
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }
        asyncio.run(cp.aput(config, restored_checkpoint, {"source": "loop", "step": 0}))

        assert "t-bug13" in cp._cached_messages
        assert "t-bug13" not in cp._session_ids

        result = asyncio.run(cp.aget_tuple(config))

        assert result is not None
        assert "t-bug13" in cp._session_ids, (
            "aget_tuple must repopulate _session_ids when only "
            "_cached_messages is populated (cross-turn aput case). "
            "Otherwise the subsequent flush silently returns at "
            "'if not session_id: return' and the turn's new messages "
            "are never persisted to Agent Memory."
        )
        client.get_chat_history.assert_called()

    def test_aget_tuple_still_short_circuits_when_both_dicts_populated(self) -> None:
        """Bug #11 protection preserved: within one turn, after the first
        aget_tuple loads from Agent Memory and populates BOTH dicts, the
        second aget_tuple must still short-circuit (no second HTTP load)."""
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        client = _make_client(
            chat_history=[
                {"role": "human", "content": "prior user"},
                {"role": "ai", "content": "prior reply"},
            ]
        )
        cp = HybridCheckpointer(client, agent_id="a1", invoker_id="i1")
        config = {"configurable": {"thread_id": "t-bug11-preserved"}}

        first = asyncio.run(cp.aget_tuple(config))
        assert first is not None
        assert "t-bug11-preserved" in cp._cached_messages
        assert "t-bug11-preserved" in cp._session_ids
        first_call_count = client.get_chat_history.call_count

        second = asyncio.run(cp.aget_tuple(config))
        assert second is not None
        assert client.get_chat_history.call_count == first_call_count, (
            "Second aget_tuple within the same turn must short-circuit "
            "(both dicts populated) — no additional Agent Memory load."
        )
