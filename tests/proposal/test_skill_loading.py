from __future__ import annotations

import unittest
from pathlib import Path

from app.core.skill_loader import RuntimeSkillLoader

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"


class ProposalSkillLoadingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.loader = RuntimeSkillLoader()
        self.loader.load_skill_roots(
            [("proposal_local", APP_ROOT / "proposal" / "skills")]
        )

    def test_propose_amount_increase_skill_loads_cleanly(self) -> None:
        descriptor = self.loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.skill_name, "propose-amount-increase")
        self.assertEqual(descriptor.layer, "proposal_local")

    def test_propose_amount_increase_skill_has_description(self) -> None:
        descriptor = self.loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        self.assertTrue(len(descriptor.header.description) > 0)

    def test_propose_amount_increase_skill_has_reference(self) -> None:
        descriptor = self.loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        ref_names = [p.name for p in descriptor.reference_paths]
        for expected in (
            "mcp_request_template.md",
            "odata_filter_template.md",
            "field_mapping.md",
            "scenarios.md",
        ):
            self.assertIn(expected, ref_names)

    def test_propose_amount_increase_reference_is_discoverable(self) -> None:
        for ref in (
            "mcp_request_template.md",
            "odata_filter_template.md",
            "field_mapping.md",
            "scenarios.md",
        ):
            content = self.loader.get_reference_content("propose-amount-increase", ref)
            self.assertIsNotNone(content, msg=f"missing reference: {ref}")
            self.assertIsInstance(content, str)


class ProposalAgentSkillLoaderTests(unittest.TestCase):
    """Tests for the ProposalAgent's _build_skill_loader with shared root."""

    def _build_agent_loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("proposal_local", APP_ROOT / "proposal" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        return loader

    def test_proposal_loader_with_shared_root_sees_business_cases(self) -> None:
        loader = self._build_agent_loader()
        descriptor = loader.get_descriptor("business-cases")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.skill_name, "business-cases")

    def test_proposal_local_skills_take_priority_over_shared(self) -> None:
        loader = self._build_agent_loader()
        descriptor = loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.layer, "proposal_local")


if __name__ == "__main__":
    unittest.main()
