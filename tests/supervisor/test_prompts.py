from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"

from app.core.skill_loader import RuntimeSkillLoader  # noqa: E402
from app.supervisor.prompts import PromptAssembler  # noqa: E402


class PromptAssemblerTests(unittest.TestCase):
    def _make_loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        return loader

    def test_builds_prompt_from_compact_runtime_summaries(self) -> None:
        loader = self._make_loader()

        prompt = PromptAssembler(loader).build_system_prompt()

        self.assertIn("Financial Department Manager", prompt)
        self.assertIn("request-dispatch", prompt)
        self.assertNotIn("Dispatch target heuristics for Phase 1 preview", prompt)

    def test_prompt_contains_department_structure(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertIn("End user", prompt)
        self.assertIn("Analyzer", prompt)
        self.assertIn("Dealer", prompt)

    def test_prompt_contains_financial_review_instruction(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "financial expertise" in prompt_lower or "review" in prompt_lower,
            "Prompt must instruct supervisor to review proposals with financial expertise",
        )

    def test_prompt_contains_context_management_rules(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertIn("case context", prompt.lower())
        self.assertIn("dispatch", prompt.lower())

    def test_prompt_verbatim_relay_covers_awaiting_input_and_await_confirm(
        self,
    ) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertIn("awaiting_input", prompt)
        self.assertIn("await_confirm", prompt)
        prompt_lower = prompt.lower()
        self.assertIn("do not output raw", prompt_lower)
        self.assertIn("plain language", prompt_lower)

    def test_prompt_contains_parameter_passing_guidance(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "parameters" in prompt_lower or "dispatch" in prompt_lower,
            "Prompt must instruct supervisor to pass parameters to specialists",
        )

    def test_prompt_contains_consolidated_never_guess_section(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertIn("never guess", prompt_lower)
        self.assertIn("never fabricate", prompt_lower)
        self.assertIn("infer", prompt_lower)
        self.assertIn("assume", prompt_lower)
        self.assertIn("never guess or assume values", prompt_lower)

    def test_prompt_contains_routing_guidance(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertIn("routing", prompt_lower)
        self.assertIn("dispatch", prompt_lower)
        self.assertIn("analyzer", prompt_lower)
        self.assertIn("dealer", prompt_lower)

    def test_prompt_contains_supported_capabilities_section(self) -> None:
        from app.guardrails.enforcer import Enforcer

        loader = self._make_loader()
        enforcer = Enforcer.from_yaml()
        prompt = PromptAssembler(loader, enforcer=enforcer).build_system_prompt()
        self.assertIn("Supported capabilities:", prompt)
        self.assertIn("amount_increase", prompt)

    def test_prompt_contains_guidance_instruction_for_unclear_intent(self) -> None:
        from app.guardrails.enforcer import Enforcer

        loader = self._make_loader()
        enforcer = Enforcer.from_yaml()
        prompt = PromptAssembler(loader, enforcer=enforcer).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertIn("guide", prompt_lower)
        self.assertIn("supported capabilities", prompt_lower)

    def test_prompt_without_enforcer_shows_fallback(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader, enforcer=None).build_system_prompt()
        self.assertIn("Supported capabilities:", prompt)

    def test_prompt_contains_scope_change_guidance(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertIn("scope change", prompt_lower)
        self.assertIn("request-dispatch", prompt_lower)

    def test_prompt_instructs_update_case_context_on_initial_parameters(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertIn("update_case_context", prompt)
        self.assertIn("persist", prompt.lower())


class PureDispatcherRoleTests(unittest.TestCase):
    """Stage 7 C3: supervisor is now a pure dispatcher (planner +
    dispatcher + difficult question handler). It must NOT have any
    MCP read tools in its tool list (Stage 7 C2 enforced via yaml),
    and the prompt must reflect this — no instructions about
    self-serving reads, no V4/V2 tool names, all reads must be
    delegated to proposal or changer.
    """

    def _make_loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        return loader

    def test_prompt_does_not_mention_query_instrument_data(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("query_instrument_data", prompt)

    def test_prompt_does_not_mention_v4_get_details_tool(self) -> None:
        """Stage 7 C3: supervisor no longer has the V4 get_Details tool;
        prompt must not refer to it."""
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", prompt)

    def test_prompt_does_not_mention_v4_metadata_tool(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("mcp_TreaFinMCP_V4_get_metadata_sap_self", prompt)

    def test_prompt_does_not_mention_v2_list_tool(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("mcp_TreaFinMCP_V2_list_Financial_Transaction", prompt)

    def test_prompt_has_write_request_boundary_rule(self) -> None:
        """Write requests must be delegated immediately, no pre-read."""
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "do not pre-read" in prompt_lower or "do not pre read" in prompt_lower,
            "Prompt must contain a write-request 'do not pre-read' rule",
        )

    def test_prompt_has_read_dispatch_rule(self) -> None:
        """Stage 7 C3: read requests must also be dispatched, not
        self-served. The prompt must communicate this boundary."""
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "dispatch" in prompt_lower,
            "Prompt must instruct supervisor to dispatch all data work",
        )

    def test_prompt_does_not_contain_v2_odata_mcp_todo(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("TODO(v2-odata-mcp)", prompt)


class SupervisorMetadataFirstTests(unittest.TestCase):
    """Stage 7 C3: the supervisor's query-deal-details SKILL is retired
    because supervisor no longer self-serves read queries. Tests in this
    class previously asserted the SKILL existed and was metadata-first;
    now they assert the opposite — the SKILL is gone."""

    def _make_loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        return loader

    def test_prompt_does_not_hardcode_main_flow_expand(self) -> None:
        loader = self._make_loader()
        prompt = PromptAssembler(loader).build_system_prompt()
        self.assertNotIn("expand=_MainFlow", prompt)
        self.assertNotIn('expand="_MainFlow"', prompt)

    def test_supervisor_query_deal_skill_retired(self) -> None:
        """Stage 7 C3: query-deal-details SKILL is removed because
        supervisor no longer self-serves read queries."""
        skill_path = (
            APP_ROOT / "supervisor" / "skills" / "query-deal-details" / "SKILL.md"
        )
        self.assertFalse(
            skill_path.exists(),
            f"Expected supervisor SKILL at {skill_path} to be deleted",
        )


if __name__ == "__main__":
    unittest.main()
