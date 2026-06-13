from __future__ import annotations

import json
import unittest

from langchain_core.messages import ToolMessage


def _tool_msg(name: str, content: str) -> ToolMessage:
    return ToolMessage(name=name, content=content, tool_call_id=f"tc-{name}")


class TestHasExecutionEvidence(unittest.TestCase):
    def test_returns_true_when_change_amount_increase_executed(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg(
                "change_amount_increase",
                json.dumps(
                    {"action": "executed", "case": "amount_increase", "result": {}}
                ),
            ),
        ]
        assert _has_execution_evidence(messages) is True

    def test_returns_true_when_premature_payment_executed(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg(
                "premature_payment",
                json.dumps({"action": "executed", "case": "premature", "result": {}}),
            ),
        ]
        assert _has_execution_evidence(messages) is True

    def test_returns_false_when_only_confirm_required(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg(
                "change_amount_increase",
                json.dumps({"action": "confirm_required", "confirmation": {}}),
            ),
        ]
        assert _has_execution_evidence(messages) is False

    def test_returns_false_when_no_change_tools_called(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg("load_skill_body", "some skill content"),
            _tool_msg("fetch_instrument_details", json.dumps({"item": 1})),
        ]
        assert _has_execution_evidence(messages) is False

    def test_returns_false_for_empty_messages(self) -> None:
        from app.changer.agent import _has_execution_evidence

        assert _has_execution_evidence([]) is False

    def test_returns_false_when_tool_returned_error_string(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg(
                "change_amount_increase",
                "Error: Missing required parameters. Do not retry.",
            ),
        ]
        assert _has_execution_evidence(messages) is False

    def test_returns_true_even_with_other_tools_present(self) -> None:
        from app.changer.agent import _has_execution_evidence

        messages = [
            _tool_msg("load_skill_body", "skill"),
            _tool_msg("fetch_deals", json.dumps({"amountIncreaseDeals": []})),
            _tool_msg(
                "change_amount_increase",
                json.dumps(
                    {"action": "executed", "case": "amount_increase", "result": {}}
                ),
            ),
        ]
        assert _has_execution_evidence(messages) is True

    def test_ignores_non_tool_messages(self) -> None:
        from app.changer.agent import _has_execution_evidence

        from langchain_core.messages import AIMessage, HumanMessage

        messages = [
            HumanMessage(content="Please execute the change"),
            AIMessage(content="I will execute now."),
        ]
        assert _has_execution_evidence(messages) is False


if __name__ == "__main__":
    unittest.main()
