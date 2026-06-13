from __future__ import annotations

import unittest
from pathlib import Path

from app.core.skill_loader import RuntimeSkillLoader

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"


class BusinessCaseSkillTests(unittest.TestCase):
    def setUp(self) -> None:
        self.loader = RuntimeSkillLoader()
        self.loader.load_skill_roots([("shared", APP_ROOT / "common" / "skills")])

    def test_business_cases_skill_loads_from_shared_root(self) -> None:
        descriptor = self.loader.get_descriptor("business-cases")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.skill_name, "business-cases")
        self.assertEqual(descriptor.layer, "shared")

    def test_business_cases_skill_has_amount_increase_reference(self) -> None:
        descriptor = self.loader.get_descriptor("business-cases")
        self.assertIsNotNone(descriptor)
        ref_names = [p.name for p in descriptor.reference_paths]
        self.assertIn("amount_increase.md", ref_names)

    def test_business_cases_body_contains_decision_framework(self) -> None:
        detail = self.loader.get_skill_detail("business-cases")
        self.assertIsNotNone(detail)
        self.assertIn("Step-by-Step Process", detail.body_markdown)

    def test_amount_increase_reference_contains_cost_optimization(self) -> None:
        content = self.loader.get_reference_content(
            "business-cases", "amount_increase.md"
        )
        self.assertIsNotNone(content)
        self.assertIn("lowest percentage rate", content.lower())


if __name__ == "__main__":
    unittest.main()
