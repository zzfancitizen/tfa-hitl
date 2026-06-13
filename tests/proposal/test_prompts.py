from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.core.skill_loader import RuntimeSkillLoader

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"


def _make_loader() -> RuntimeSkillLoader:
    loader = RuntimeSkillLoader()
    loader.load_skill_roots([("proposal_local", APP_ROOT / "proposal" / "skills")])
    return loader


def _make_stub_tool(name: str, description: str) -> MagicMock:
    t = MagicMock()
    t.name = name
    t.description = description
    return t


class ProposalPromptTests(unittest.TestCase):
    def _build_prompt(self, tools: list[MagicMock] | None = None) -> str:
        from app.proposal.prompts import ProposalPromptAssembler

        loader = _make_loader()
        assembler = ProposalPromptAssembler(loader)
        return assembler.build_system_prompt(tools=tools or [])

    def test_prompt_contains_role(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("Analyzer", prompt)

    def test_prompt_contains_department_context(self) -> None:
        prompt = self._build_prompt()
        self.assertTrue(
            "Department Manager" in prompt or "Manager" in prompt,
            "Prompt must reference the Department Manager",
        )

    def test_prompt_contains_cost_optimization_hint(self) -> None:
        prompt = self._build_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "cost optimization" in prompt_lower or "lowest" in prompt_lower,
            "Prompt must mention cost optimization or lowest cost",
        )

    def test_prompt_contains_skill_summaries(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("propose-amount-increase", prompt)
        self.assertIn("propose-premature", prompt)

    def test_prompt_contains_tool_summaries(self) -> None:
        tools = [
            _make_stub_tool("fetch_deals", "Fetch treasury deals matching criteria"),
            _make_stub_tool("load_skill_body", "Load skill instructions"),
        ]
        prompt = self._build_prompt(tools=tools)
        self.assertIn("fetch_deals", prompt)
        self.assertIn("load_skill_body", prompt)
        self.assertIn("Fetch treasury deals matching criteria", prompt)

    def test_prompt_does_not_contain_hardcoded_output_schema(self) -> None:
        prompt = self._build_prompt()
        self.assertNotIn("increaseAmount", prompt)
        self.assertNotIn("paymentDate", prompt)
        self.assertNotIn("OUTPUT SCHEMA", prompt)

    def test_prompt_contains_workflow_hint(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("skill", prompt.lower())
        self.assertIn("missing", prompt.lower())

    def test_prompt_contains_data_fidelity_instruction(self) -> None:
        prompt = self._build_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "exact" in prompt_lower
            or "faithfully" in prompt_lower
            or "verbatim" in prompt_lower,
            "Prompt must instruct the LLM to reproduce tool data exactly",
        )

    def test_prompt_contains_empty_results_guidance(self) -> None:
        prompt = self._build_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "empty result" in prompt_lower or "no matching" in prompt_lower,
            "Prompt must instruct the LLM on how to handle empty query results",
        )
        self.assertIn(
            '"success"',
            prompt[prompt_lower.find("empty result") :]
            if "empty result" in prompt_lower
            else prompt,
            "Empty-results guidance must instruct the LLM to return status success",
        )

    def test_prompt_no_json_format_instructions(self) -> None:
        prompt = self._build_prompt()
        self.assertNotIn("EXACTLY this JSON format", prompt)
        self.assertNotIn("code fences", prompt)
        self.assertNotIn("raw JSON object", prompt)

    def test_prompt_mentions_automatic_structuring(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("automatically structured", prompt)

    def test_prompt_does_not_reference_dead_input_fields(self) -> None:
        prompt = self._build_prompt()
        self.assertNotIn("keywords_user", prompt)
        self.assertNotIn("isNewConversation", prompt)
        self.assertNotIn("conversationSummary", prompt)

    def test_prompt_assembler_with_empty_loader(self) -> None:
        from app.proposal.prompts import ProposalPromptAssembler

        empty_loader = RuntimeSkillLoader()
        assembler = ProposalPromptAssembler(empty_loader)
        prompt = assembler.build_system_prompt(tools=[])
        self.assertIn("Analyzer", prompt)
        self.assertIsInstance(prompt, str)

    def test_prompt_contains_tool_error_recovery_guidance(self) -> None:
        prompt = self._build_prompt()
        prompt_lower = prompt.lower()
        self.assertTrue(
            "tool call returns an error" in prompt_lower
            or "tool returns an error" in prompt_lower,
            "Prompt must instruct the LLM on how to handle tool errors",
        )
        self.assertIn(
            "do not guess",
            prompt_lower,
            "Prompt must tell the LLM not to guess values on tool error",
        )


class ProposalSingleDealDetailTests(unittest.TestCase):
    """Stage 4 / Commit 5: proposal SKILLs and prompt teach the LLM to use
    `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` for single-deal
    detail queries (e.g. user follow-ups about one specific deal already
    proposed). Multi-deal list scenarios continue to use V2 list_Financial_Transaction.
    """

    def _build_prompt(self) -> str:
        from app.proposal.prompts import ProposalPromptAssembler

        loader = _make_loader()
        assembler = ProposalPromptAssembler(loader)
        return assembler.build_system_prompt(tools=[])

    def test_prompt_mentions_v4_get_details_for_single_deal(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", prompt)

    def _read_skill(self, slug: str) -> str:
        path = APP_ROOT / "proposal" / "skills" / slug / "SKILL.md"
        return path.read_text(encoding="utf-8")

    def test_propose_amount_increase_skill_has_single_deal_section(self) -> None:
        body = self._read_skill("propose-amount-increase")
        self.assertIn("Single-Deal Detail", body)
        self.assertIn("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", body)

    def test_propose_premature_skill_has_single_deal_section(self) -> None:
        body = self._read_skill("propose-premature")
        self.assertIn("Single-Deal Detail", body)
        self.assertIn("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", body)


class ProposalMetadataFirstTests(unittest.TestCase):
    """Stage 4 cleanup: SKILLs and prompt must NOT hardcode any V4 expand
    nav property name. Schema is the source of truth; LLM must call the
    V4 metadata tool to discover nav properties before constructing
    expand arguments.
    """

    def _build_prompt(self) -> str:
        from app.proposal.prompts import ProposalPromptAssembler

        loader = _make_loader()
        assembler = ProposalPromptAssembler(loader)
        return assembler.build_system_prompt(tools=[])

    def _read_skill(self, slug: str) -> str:
        path = APP_ROOT / "proposal" / "skills" / slug / "SKILL.md"
        return path.read_text(encoding="utf-8")

    def test_prompt_does_not_hardcode_main_flow_expand(self) -> None:
        prompt = self._build_prompt()
        self.assertNotIn("expand=_MainFlow", prompt)
        self.assertNotIn('expand="_MainFlow"', prompt)

    def test_prompt_directs_to_metadata_tool_for_expand(self) -> None:
        prompt = self._build_prompt()
        self.assertIn("mcp_TreaFinMCP_V4_get_metadata_sap_self", prompt)

    def test_amount_increase_skill_does_not_hardcode_main_flow_expand(self) -> None:
        body = self._read_skill("propose-amount-increase")
        self.assertNotIn("expand=_MainFlow", body)
        self.assertNotIn('expand="_MainFlow"', body)

    def test_premature_skill_does_not_hardcode_main_flow_expand(self) -> None:
        body = self._read_skill("propose-premature")
        self.assertNotIn("expand=_MainFlow", body)
        self.assertNotIn('expand="_MainFlow"', body)

    def test_amount_increase_skill_directs_to_metadata_tool(self) -> None:
        body = self._read_skill("propose-amount-increase")
        self.assertIn("mcp_TreaFinMCP_V4_get_metadata_sap_self", body)

    def test_premature_skill_directs_to_metadata_tool(self) -> None:
        body = self._read_skill("propose-premature")
        self.assertIn("mcp_TreaFinMCP_V4_get_metadata_sap_self", body)


if __name__ == "__main__":
    unittest.main()
