from __future__ import annotations

import unittest

from pydantic import ValidationError

from app.common.types import AgentResponse, AgentStatus, AgentStreamEvent


class AgentStatusEnumTests(unittest.TestCase):
    """Tests for the AgentStatus string enum."""

    def test_enum_has_required_members(self) -> None:
        expected = {"working", "awaiting_input", "completed", "error", "await_confirm"}
        actual = {member.value for member in AgentStatus}
        self.assertEqual(expected, actual)

    def test_enum_is_string_enum(self) -> None:
        self.assertIsInstance(AgentStatus.completed, str)
        self.assertEqual(AgentStatus.completed, "completed")

    def test_enum_members_equal_their_string_value(self) -> None:
        for member in AgentStatus:
            self.assertEqual(member, member.value)


class AgentResponseStatusTests(unittest.TestCase):
    """C3: AgentResponse.status must align with AgentStatus enum values."""

    def test_accepts_awaiting_input(self) -> None:
        r = AgentResponse(status="awaiting_input", message="Need more info")
        self.assertEqual(r.status, "awaiting_input")

    def test_accepts_completed(self) -> None:
        r = AgentResponse(status="completed", message="Done")
        self.assertEqual(r.status, "completed")

    def test_accepts_error(self) -> None:
        r = AgentResponse(status="error", message="Boom")
        self.assertEqual(r.status, "error")

    def test_rejects_old_input_required_literal(self) -> None:
        with self.assertRaises(ValidationError):
            AgentResponse(status="input_required", message="old literal")

    def test_rejects_unknown_status(self) -> None:
        with self.assertRaises(ValidationError):
            AgentResponse(status="bogus", message="nope")


class AgentStreamEventStatusTests(unittest.TestCase):
    """Tests for AgentStreamEvent with status field."""

    def test_event_has_status_field(self) -> None:
        event = AgentStreamEvent(status=AgentStatus.completed, content="done")
        self.assertEqual(event.status, AgentStatus.completed)
        self.assertEqual(event.content, "done")

    def test_event_to_dict_includes_status(self) -> None:
        event = AgentStreamEvent(status=AgentStatus.awaiting_input, content="Need info")
        d = event.to_event_dict()
        self.assertEqual(d["status"], "awaiting_input")
        self.assertEqual(d["content"], "Need info")

    def test_to_event_dict_contains_only_status_and_content(self) -> None:
        event = AgentStreamEvent(status=AgentStatus.working, content="x")
        d = event.to_event_dict()
        self.assertEqual({"status", "content"}, set(d.keys()))

    def test_to_event_dict_all_statuses(self) -> None:
        for status in AgentStatus:
            d = AgentStreamEvent(status=status, content="x").to_event_dict()
            self.assertEqual(d["status"], status.value, f"{status}")
            self.assertEqual(d["content"], "x", f"{status}")
            self.assertEqual({"status", "content"}, set(d.keys()), f"{status}")


if __name__ == "__main__":
    unittest.main()
