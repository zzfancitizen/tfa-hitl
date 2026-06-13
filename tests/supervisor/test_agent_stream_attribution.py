"""Stage 9 — supervisor stream tool attribution.

Stage 7 J8 + Stage 8 J9 produced misleading developer logs:
    agent_name=supervisor used_tool=mcp_TreaFinMCP_V4_*
    agent_name=supervisor used_tool=run_python_sandbox

These tools live in proposal/changer, not supervisor. The hardcoded
``"agent_name": "supervisor"`` in supervisor's stream emit paths was
wrong.

The fix: a per-request map from dispatch tool ``run_id`` to its
target agent name; for any later event, scan ``parent_ids`` for a
known dispatch run_id and attribute the event accordingly. Falls
back to ``"supervisor"`` when no mapping is found.
"""

from __future__ import annotations

from app.supervisor.agent import _resolve_originating_agent_for_event


class TestResolveOriginatingAgentForEvent:
    """Pure-function classifier; no LangGraph, no async."""

    def test_no_parent_ids_match_returns_supervisor(self) -> None:
        event = {"parent_ids": ["unrelated-1", "unrelated-2"]}
        dispatch_run_target: dict[str, str] = {"dispatch-X": "proposal"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "supervisor"

    def test_empty_parent_ids_returns_supervisor(self) -> None:
        event: dict[str, object] = {"parent_ids": []}
        dispatch_run_target: dict[str, str] = {"dispatch-X": "proposal"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "supervisor"

    def test_missing_parent_ids_field_returns_supervisor(self) -> None:
        event: dict[str, object] = {}
        dispatch_run_target: dict[str, str] = {"dispatch-X": "proposal"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "supervisor"

    def test_parent_ids_match_dispatch_to_proposal(self) -> None:
        event = {"parent_ids": ["root", "intermediate", "dispatch-X", "child"]}
        dispatch_run_target: dict[str, str] = {"dispatch-X": "proposal"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "proposal"

    def test_parent_ids_match_dispatch_to_changer(self) -> None:
        event = {"parent_ids": ["root", "dispatch-Y"]}
        dispatch_run_target: dict[str, str] = {"dispatch-Y": "changer"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "changer"

    def test_uuid_parent_ids_str_cast(self) -> None:
        """parent_ids may be UUID objects; resolver must str-cast."""
        import uuid

        run_id = uuid.uuid4()
        event = {"parent_ids": [run_id]}
        dispatch_run_target: dict[str, str] = {str(run_id): "proposal"}

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "proposal"

    def test_first_matching_parent_id_wins(self) -> None:
        """If multiple parent_ids match, the first one wins."""
        event = {"parent_ids": ["dispatch-A", "dispatch-B"]}
        dispatch_run_target: dict[str, str] = {
            "dispatch-A": "proposal",
            "dispatch-B": "changer",
        }

        result = _resolve_originating_agent_for_event(event, dispatch_run_target)

        assert result == "proposal"
