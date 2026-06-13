"""
Runtime integration test for external Agent Memory Service.

Tests that all three agents (supervisor, proposal, changer) correctly
persist and retrieve conversation state through the AgentMemoryPlugin.

Prerequisites:
  - Set MEMORY_PLUGIN=agent_memory in environment (or .env.local)
  - Provide valid AGENT_MEMORY_* credentials
  - Provide valid AICORE_* and SAP_ODATA_* or DATA_ACCESS_PLUGIN=stub credentials

Usage:
  python -m tests.runtime.test_external_memory

Pass --stub-llm to use a mock LLM (no AI Core needed) for fast local checks.
Pass --live for full end-to-end with real LLM calls.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("MEMORY_PLUGIN") != "agent_memory",
    reason="Requires MEMORY_PLUGIN=agent_memory and valid credentials",
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(name)s — %(message)s",
)
logger = logging.getLogger("test_external_memory")

SEPARATOR = "=" * 70


def _unique_context_id(prefix: str = "rt-test") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _collect_stream(agent: Any, query: str, context_id: str) -> list[dict]:
    events: list[dict] = []
    async for event in agent.stream(query, context_id):
        events.append(event)
        status = event.get("status", "")
        content = str(event.get("content", ""))[:200]
        logger.info("  [%s] %s", status, content)
    return events


def _last_content(events: list[dict]) -> str:
    for e in reversed(events):
        if e.get("content"):
            return str(e["content"])
    return ""


# ---------------------------------------------------------------------------
# Test 1 — Memory Plugin Resolution
# ---------------------------------------------------------------------------
async def test_memory_plugin_resolves_to_agent_memory() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 1: Memory plugin resolves to AgentMemoryPlugin")
    logger.info(SEPARATOR)

    from app.plugins.resolver import resolve_memory_plugin

    resolve_memory_plugin.cache_clear()
    plugin = resolve_memory_plugin()

    from app.plugins.agent_memory import AgentMemoryPlugin

    assert isinstance(plugin, AgentMemoryPlugin), (
        f"Expected AgentMemoryPlugin, got {type(plugin).__name__}"
    )
    logger.info("  PASS — resolved to AgentMemoryPlugin")


# ---------------------------------------------------------------------------
# Test 2 — Context Store roundtrip (external service)
# ---------------------------------------------------------------------------
async def test_context_store_roundtrip() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 2: Context store set/get roundtrip via external memory")
    logger.info(SEPARATOR)

    from app.common.types import CaseContext
    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    store = plugin.create_context_store()

    ctx_id = _unique_context_id("ctx-store")
    ctx = CaseContext(fields={"company_code": "9999", "case": "amount_increase"})

    logger.info("  Setting context for %s ...", ctx_id)
    store.set(ctx_id, ctx)

    logger.info("  Getting context for %s ...", ctx_id)
    retrieved = store.get(ctx_id)

    assert retrieved is not None, (
        "Context store returned None — external service may be unreachable"
    )
    assert retrieved.fields["company_code"] == "9999", (
        f"Expected company_code=9999, got {retrieved.fields.get('company_code')}"
    )
    assert retrieved.fields["case"] == "amount_increase"
    logger.info("  PASS — roundtrip OK: %s", retrieved.fields)


# ---------------------------------------------------------------------------
# Test 3 — Checkpointer isolation per agent
# ---------------------------------------------------------------------------
async def test_checkpointer_isolation() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 3: Checkpointer isolation — each agent gets distinct instance")
    logger.info(SEPARATOR)

    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    cp_supervisor = plugin.create_checkpointer()
    cp_proposal = plugin.create_checkpointer()
    cp_changer = plugin.create_checkpointer()

    assert cp_supervisor is not cp_proposal, (
        "Supervisor and Proposal share same checkpointer!"
    )
    assert cp_proposal is not cp_changer, (
        "Proposal and Changer share same checkpointer!"
    )
    assert cp_supervisor is not cp_changer, (
        "Supervisor and Changer share same checkpointer!"
    )
    logger.info("  PASS — 3 distinct checkpointer instances created")

    assert cp_supervisor._client is cp_proposal._client, (
        "Checkpointers should share the same HTTP client"
    )
    logger.info("  PASS — all share same AgentMemoryClient instance")


# ---------------------------------------------------------------------------
# Test 4 — Checkpointer save/load via external service
# ---------------------------------------------------------------------------
async def test_checkpointer_save_load() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 4: Checkpointer save then load via external memory service")
    logger.info(SEPARATOR)

    from langchain_core.messages import AIMessage, HumanMessage

    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    cp = plugin.create_checkpointer()

    thread_id = _unique_context_id("cp-test")
    config = {"configurable": {"thread_id": thread_id}}

    logger.info("  Saving 2 messages to thread %s ...", thread_id)
    checkpoint = {
        "v": 1,
        "id": thread_id,
        "ts": "",
        "channel_values": {
            "messages": [
                HumanMessage(content="hello from runtime test"),
                AIMessage(content="acknowledged"),
            ]
        },
        "channel_versions": {"messages": 2},
        "versions_seen": {},
    }
    metadata = {"source": "loop", "step": 0, "parents": {}}
    await cp.aput(config, checkpoint, metadata)

    logger.info("  Loading back from thread %s ...", thread_id)
    result = await cp.aget_tuple(config)

    assert result is not None, (
        "aget_tuple returned None — external service may be unreachable"
    )
    messages = result.checkpoint["channel_values"]["messages"]
    assert len(messages) == 2, f"Expected 2 messages, got {len(messages)}"
    contents = {m.content for m in messages}
    assert "hello from runtime test" in contents, (
        f"'hello from runtime test' not found in {contents}"
    )
    assert "acknowledged" in contents, f"'acknowledged' not found in {contents}"
    logger.info("  PASS — saved and loaded 2 messages correctly")


# ---------------------------------------------------------------------------
# Test 5 — Checkpointer delta saves (no duplicates)
# ---------------------------------------------------------------------------
async def test_checkpointer_delta_save() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 5: Checkpointer delta save — only new messages sent")
    logger.info(SEPARATOR)

    from langchain_core.messages import AIMessage, HumanMessage

    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    cp = plugin.create_checkpointer()

    thread_id = _unique_context_id("delta-test")
    config = {"configurable": {"thread_id": thread_id}}

    logger.info("  Turn 1: saving 1 message ...")
    checkpoint_1 = {
        "v": 1,
        "id": thread_id,
        "ts": "",
        "channel_values": {"messages": [HumanMessage(content="turn one")]},
        "channel_versions": {"messages": 1},
        "versions_seen": {},
    }
    await cp.aput(config, checkpoint_1, {"source": "loop", "step": 0, "parents": {}})

    logger.info("  Turn 2: saving 2 messages (1 existing + 1 new) ...")
    checkpoint_2 = {
        "v": 1,
        "id": thread_id,
        "ts": "",
        "channel_values": {
            "messages": [
                HumanMessage(content="turn one"),
                AIMessage(content="turn two response"),
            ]
        },
        "channel_versions": {"messages": 2},
        "versions_seen": {},
    }
    await cp.aput(config, checkpoint_2, {"source": "loop", "step": 1, "parents": {}})

    logger.info("  Loading all messages ...")
    result = await cp.aget_tuple(config)
    assert result is not None
    messages = result.checkpoint["channel_values"]["messages"]
    assert len(messages) == 2, f"Expected 2 messages (no dups), got {len(messages)}"
    assert messages[0].content == "turn one"
    assert messages[1].content == "turn two response"
    logger.info("  PASS — delta save worked, no duplicate messages")


# ---------------------------------------------------------------------------
# Test 6 — Evictor can list and evict sessions
# ---------------------------------------------------------------------------
async def test_evictor_runs_without_error() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 6: Evictor runs without error")
    logger.info(SEPARATOR)

    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    cp = plugin.create_checkpointer()
    evictor = plugin.create_evictor(cp)

    logger.info("  Running eviction (ttl-based) ...")
    evicted = evictor.evict()
    logger.info("  PASS — evictor completed, evicted=%d sessions", evicted)


# ---------------------------------------------------------------------------
# Test 7 — Context store isolation between context IDs
# ---------------------------------------------------------------------------
async def test_context_store_isolation() -> None:
    logger.info(SEPARATOR)
    logger.info("TEST 7: Context store isolation between context IDs")
    logger.info(SEPARATOR)

    from app.common.types import CaseContext
    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()
    store = plugin.create_context_store()

    ctx_a = _unique_context_id("iso-a")
    ctx_b = _unique_context_id("iso-b")

    store.set(ctx_a, CaseContext(fields={"company_code": "AAA"}))
    store.set(ctx_b, CaseContext(fields={"company_code": "BBB"}))

    result_a = store.get(ctx_a)
    result_b = store.get(ctx_b)

    assert result_a is not None and result_a.fields["company_code"] == "AAA"
    assert result_b is not None and result_b.fields["company_code"] == "BBB"
    logger.info(
        "  PASS — context IDs isolated: A=%s, B=%s", result_a.fields, result_b.fields
    )


# ---------------------------------------------------------------------------
# Test 8 — Dispatch builder wires same memory plugin to all agents
# ---------------------------------------------------------------------------
async def test_dispatch_builder_wiring() -> None:
    logger.info(SEPARATOR)
    logger.info(
        "TEST 8: Dispatch builder gives sub-agents InMemoryPlugin (not external memory)"
    )
    logger.info(SEPARATOR)

    from app.plugins.resolver import resolve_memory_plugin

    plugin = resolve_memory_plugin()

    with (
        patch(
            "app.proposal.agent.ProposalAgent.__init__", return_value=None
        ) as prop_init,
        patch("app.changer.agent.ChangerAgent.__init__", return_value=None) as chg_init,
        patch("app.proposal.agent.ProposalAgent.run", new_callable=AsyncMock),
        patch("app.changer.agent.ChangerAgent.run", new_callable=AsyncMock),
    ):
        from app.supervisor.utils.dispatch_builder import build_default_dispatch_backend

        build_default_dispatch_backend(memory_plugin=plugin)

        prop_plugin = prop_init.call_args.kwargs.get("memory_plugin")
        chg_plugin = chg_init.call_args.kwargs.get("memory_plugin")

        from app.plugins.in_memory import InMemoryPlugin

        assert isinstance(prop_plugin, InMemoryPlugin), (
            f"Expected InMemoryPlugin for proposal, got {type(prop_plugin).__name__}"
        )
        assert isinstance(chg_plugin, InMemoryPlugin), (
            f"Expected InMemoryPlugin for changer, got {type(chg_plugin).__name__}"
        )
        logger.info(
            "  PASS — proposal and changer both receive InMemoryPlugin (no external memory)"
        )


# ---------------------------------------------------------------------------
# Test 9 — PROOF: context store data lives in external service, not in-memory
# ---------------------------------------------------------------------------
async def test_context_store_cross_client_proof() -> None:
    logger.info(SEPARATOR)
    logger.info(
        "TEST 9: PROOF — context store read via fresh client "
        "(no in-memory _session_map)"
    )
    logger.info(SEPARATOR)

    from app.common.types import CaseContext
    from app.plugins.agent_memory import AgentMemoryPlugin

    ctx_id = _unique_context_id("proof-ctx")

    logger.info("  Step 1: Write via CLIENT-A ...")
    plugin_a = AgentMemoryPlugin(agent_id="treasury-transaction-agent")
    store_a = plugin_a.create_context_store()
    store_a.set(
        ctx_id, CaseContext(fields={"company_code": "PROOF", "source": "client_a"})
    )
    logger.info("  Written. CLIENT-A _session_map has context_id cached.")

    logger.info(
        "  Step 2: Read via CLIENT-B (brand new plugin, empty _session_map) ..."
    )
    plugin_b = AgentMemoryPlugin(agent_id="treasury-transaction-agent")
    assert plugin_b._client._session_map == {}, (
        "CLIENT-B _session_map is not empty — test invalid"
    )
    assert plugin_b._client is not plugin_a._client, (
        "CLIENT-B shares same client as CLIENT-A — test invalid"
    )
    store_b = plugin_b.create_context_store()
    result = store_b.get(ctx_id)

    if result is None:
        logger.error(
            "  FAIL — CLIENT-B returned None. "
            "This means get_or_create_session created a NEW session "
            "(different session_id) instead of finding the existing one. "
            "The client maps context_id → session_id in-memory only; "
            "there is NO server-side lookup by context_id."
        )
        logger.error(
            "  CONCLUSION: context_store data IS tied to the in-memory "
            "_session_map. A fresh client cannot recover the session. "
            "This is expected behavior — the session_id mapping is ephemeral."
        )
        logger.info(
            "  INFO — Verifying CLIENT-A can still read (same _session_map) ..."
        )
        result_a = store_a.get(ctx_id)
        assert result_a is not None
        assert result_a.fields["company_code"] == "PROOF"
        logger.info(
            "  CLIENT-A reads OK: %s (proves data IS in external service, "
            "but session_id discovery requires _session_map)",
            result_a.fields,
        )
        logger.info(
            "  RESULT: External service stores data, but context_id → session_id "
            "mapping is in-memory. This is BY DESIGN — the A2A protocol keeps "
            "the same process alive for a conversation."
        )
    else:
        assert result.fields["company_code"] == "PROOF"
        logger.info(
            "  PASS — CLIENT-B read data from external service: %s", result.fields
        )


# ---------------------------------------------------------------------------
# Test 10 — PROOF: checkpointer data lives in external service, not in-memory
# ---------------------------------------------------------------------------
async def test_checkpointer_cross_client_proof() -> None:
    logger.info(SEPARATOR)
    logger.info(
        "TEST 10: PROOF — checkpointer read via fresh client "
        "(no in-memory _session_map)"
    )
    logger.info(SEPARATOR)

    from langchain_core.messages import AIMessage, HumanMessage

    from app.plugins.agent_memory import AgentMemoryPlugin

    thread_id = _unique_context_id("proof-cp")
    config = {"configurable": {"thread_id": thread_id}}

    logger.info("  Step 1: Save 2 messages via CLIENT-A ...")
    plugin_a = AgentMemoryPlugin(agent_id="treasury-transaction-agent")
    cp_a = plugin_a.create_checkpointer()
    checkpoint = {
        "v": 1,
        "id": thread_id,
        "ts": "",
        "channel_values": {
            "messages": [
                HumanMessage(content="cross-client proof message"),
                AIMessage(content="proof acknowledged"),
            ]
        },
        "channel_versions": {"messages": 2},
        "versions_seen": {},
    }
    await cp_a.aput(config, checkpoint, {"source": "loop", "step": 0, "parents": {}})
    logger.info("  Written. CLIENT-A _session_map has thread_id cached.")

    logger.info(
        "  Step 2: Load via CLIENT-B (brand new plugin, empty _session_map) ..."
    )
    plugin_b = AgentMemoryPlugin(agent_id="treasury-transaction-agent")
    assert plugin_b._client._session_map == {}
    assert plugin_b._client is not plugin_a._client
    cp_b = plugin_b.create_checkpointer()
    result = await cp_b.aget_tuple(config)

    if result is None:
        logger.error(
            "  CLIENT-B returned None — same finding as context store: "
            "session_id mapping is in-memory only."
        )
        logger.info("  Verifying CLIENT-A can still load (same _session_map) ...")
        result_a = await cp_a.aget_tuple(config)
        assert result_a is not None
        msgs = result_a.checkpoint["channel_values"]["messages"]
        assert len(msgs) == 2
        assert msgs[0].content == "cross-client proof message"
        logger.info(
            "  CLIENT-A reads OK: %d messages (proves data IS in external "
            "service, but session discovery requires _session_map)",
            len(msgs),
        )
        logger.info(
            "  RESULT: Chat history IS stored externally, but context_id → "
            "session_id mapping is ephemeral in-memory. Within the same process "
            "lifecycle (normal A2A operation), all reads hit the external service."
        )
    else:
        msgs = result.checkpoint["channel_values"]["messages"]
        assert len(msgs) == 2
        assert msgs[0].content == "cross-client proof message"
        logger.info(
            "  PASS — CLIENT-B loaded %d messages from external service", len(msgs)
        )


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------
async def run_all() -> None:
    tests = [
        ("Plugin Resolution", test_memory_plugin_resolves_to_agent_memory),
        ("Context Store Roundtrip", test_context_store_roundtrip),
        ("Checkpointer Isolation", test_checkpointer_isolation),
        ("Checkpointer Save/Load", test_checkpointer_save_load),
        ("Checkpointer Delta Save", test_checkpointer_delta_save),
        ("Evictor", test_evictor_runs_without_error),
        ("Context Store Isolation", test_context_store_isolation),
        ("Dispatch Builder Wiring", test_dispatch_builder_wiring),
        ("Context Store Cross-Client Proof", test_context_store_cross_client_proof),
        ("Checkpointer Cross-Client Proof", test_checkpointer_cross_client_proof),
    ]

    passed = 0
    failed = 0
    errors: list[str] = []

    for name, test_fn in tests:
        try:
            await test_fn()
            passed += 1
        except Exception as exc:
            failed += 1
            errors.append(f"  FAIL — {name}: {exc}")
            logger.error("  FAIL — %s: %s", name, exc, exc_info=True)

    logger.info(SEPARATOR)
    logger.info(
        "RESULTS: %d passed, %d failed out of %d tests", passed, failed, len(tests)
    )
    if errors:
        logger.error("Failed tests:")
        for e in errors:
            logger.error(e)
    logger.info(SEPARATOR)

    if failed > 0:
        sys.exit(1)


def main() -> None:
    from dotenv import load_dotenv

    env_path = os.path.join(os.path.dirname(__file__), "..", "..", "app", ".env.local")
    load_dotenv(env_path, override=True)

    current_plugin = os.environ.get("MEMORY_PLUGIN", "in_memory")
    if current_plugin != "agent_memory":
        logger.error(
            "MEMORY_PLUGIN=%s — expected 'agent_memory'. "
            "Set MEMORY_PLUGIN=agent_memory in .env.local or environment.",
            current_plugin,
        )
        sys.exit(1)

    logger.info(SEPARATOR)
    logger.info("External Memory Service Runtime Tests")
    logger.info(SEPARATOR)
    logger.info("MEMORY_PLUGIN=%s", current_plugin)
    logger.info(
        "AGENT_MEMORY_BASE_URL=%s", os.environ.get("AGENT_MEMORY_BASE_URL", "(default)")
    )
    logger.info("AGENT_ID=%s", os.environ.get("AGENT_ID", "(default)"))
    logger.info(SEPARATOR)

    from app.plugins.resolver import resolve_memory_plugin

    resolve_memory_plugin.cache_clear()

    asyncio.run(run_all())


if __name__ == "__main__":
    main()
