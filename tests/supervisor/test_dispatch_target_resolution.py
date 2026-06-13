"""Tests for ``_resolve_dispatch_target_for_event``.

The supervisor's stream-event attribution maps a dispatch tool's
``run_id`` to its target agent so that later sub-agent tool events can
be attributed via ``parent_ids``. The single ``dispatch_to_specialist``
tool exposes ``target_agent_name`` directly on its tool input, so the
resolver simply reads it from ``event.data.input``.
"""

from __future__ import annotations

from app.supervisor.agent import _resolve_dispatch_target_for_event


class TestResolveDispatchTargetForEvent:
    def test_dispatch_to_specialist_reads_target_from_event_input(self) -> None:
        event = {
            "data": {
                "input": {
                    "target_agent_name": "proposal",
                    "normalized_user_request": "build proposal",
                }
            }
        }

        target = _resolve_dispatch_target_for_event(
            tool_name="dispatch_to_specialist",
            event=event,
        )

        assert target == "proposal"

    def test_dispatch_to_specialist_with_changer_target(self) -> None:
        event = {
            "data": {
                "input": {
                    "target_agent_name": "changer",
                    "normalized_user_request": "execute change",
                }
            }
        }

        target = _resolve_dispatch_target_for_event(
            tool_name="dispatch_to_specialist",
            event=event,
        )

        assert target == "changer"

    def test_dispatch_to_specialist_returns_none_without_target(self) -> None:
        event: dict = {"data": {"input": {"normalized_user_request": "x"}}}

        target = _resolve_dispatch_target_for_event(
            tool_name="dispatch_to_specialist",
            event=event,
        )

        assert target is None

    def test_non_dispatch_tool_returns_none(self) -> None:
        event: dict = {"data": {"input": {"target_agent_name": "proposal"}}}

        target = _resolve_dispatch_target_for_event(
            tool_name="some_other_tool",
            event=event,
        )

        assert target is None
