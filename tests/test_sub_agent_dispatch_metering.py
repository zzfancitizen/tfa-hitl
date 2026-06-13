from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSubAgentDispatchHasNoParentSideHook(unittest.TestCase):
    """Step 6 invariant: parent supervisor must NOT call record_internal_llm_call
    when dispatching to proposal/changer. Sub-agent contributes via the shared
    request-scoped StepCounter through its own tool calls.
    """

    def test_no_record_internal_llm_call_in_proposal_or_changer_modules(self) -> None:
        for module_path in (
            REPO_ROOT / "app/proposal/agent.py",
            REPO_ROOT / "app/changer/agent.py",
        ):
            text = module_path.read_text(encoding="utf-8")
            self.assertNotIn(
                "record_internal_llm_call",
                text,
                f"{module_path} must not record INTERNAL_LLM_CALL — would double-count",
            )

    def test_no_step_counter_imports_in_sub_agent_modules(self) -> None:
        for module_path in (
            REPO_ROOT / "app/proposal/agent.py",
            REPO_ROOT / "app/changer/agent.py",
        ):
            text = module_path.read_text(encoding="utf-8")
            self.assertNotIn(
                "from app.core.metering",
                text,
                f"{module_path} must not import metering hooks — sub-agents share parent StepCounter via dispatch tool, not direct hooks",
            )


class TestSubAgentNoDeprecatedEventLoop(unittest.TestCase):
    """Sub-agent invoke paths must not use deprecated `asyncio.get_event_loop()`.

    Use `asyncio.get_running_loop()` (raises if no running loop, surfacing
    misuse) or `asyncio.create_task(asyncio.to_thread(...))` for fire-and-forget.
    """

    def test_proposal_does_not_call_get_event_loop(self) -> None:
        text = (REPO_ROOT / "app/proposal/agent.py").read_text(encoding="utf-8")
        self.assertNotIn("asyncio.get_event_loop()", text)

    def test_changer_does_not_call_get_event_loop(self) -> None:
        text = (REPO_ROOT / "app/changer/agent.py").read_text(encoding="utf-8")
        self.assertNotIn("asyncio.get_event_loop()", text)


class TestSubAgentDocumentsStepCounterExclusion(unittest.TestCase):
    """Sub-agent run() methods must document why they don't add their own
    intent/format step records (parent supervisor already counts the dispatch
    tool call — sub-agent intent/format would double-count from the user's POV).
    """

    def test_proposal_documents_step_record_exclusion(self) -> None:
        text = (REPO_ROOT / "app/proposal/agent.py").read_text(encoding="utf-8")
        self.assertIn("StepCounter", text)
        self.assertIn("dispatch tool call", text)

    def test_changer_documents_step_record_exclusion(self) -> None:
        text = (REPO_ROOT / "app/changer/agent.py").read_text(encoding="utf-8")
        self.assertIn("StepCounter", text)
        self.assertIn("dispatch tool call", text)


if __name__ == "__main__":
    unittest.main()
