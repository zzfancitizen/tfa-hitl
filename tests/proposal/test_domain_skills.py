from __future__ import annotations

import unittest
from pathlib import Path

from app.core.skill_loader import RuntimeSkillLoader

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"


class DomainSkillTests(unittest.TestCase):
    def setUp(self) -> None:
        self.loader = RuntimeSkillLoader()
        self.loader.load_skill_roots(
            [("proposal_local", APP_ROOT / "proposal" / "skills")]
        )

    def test_propose_amount_increase_skill_loads(self) -> None:
        descriptor = self.loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.skill_name, "propose-amount-increase")
        self.assertEqual(descriptor.layer, "proposal_local")

    def test_propose_amount_increase_has_description(self) -> None:
        descriptor = self.loader.get_descriptor("propose-amount-increase")
        self.assertIsNotNone(descriptor)
        self.assertTrue(len(descriptor.header.description) > 0)

    def test_propose_amount_increase_body_contains_workflow(self) -> None:
        detail = self.loader.get_skill_detail("propose-amount-increase")
        self.assertIsNotNone(detail)
        self.assertIn("Workflow", detail.body_markdown)

    def test_propose_amount_increase_has_reference(self) -> None:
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

    def test_propose_premature_skill_loads(self) -> None:
        descriptor = self.loader.get_descriptor("propose-premature")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.skill_name, "propose-premature")

    def test_both_skills_coexist(self) -> None:
        names = {d.skill_name for d in self.loader.list_skill_descriptors()}
        self.assertIn("propose-amount-increase", names)
        self.assertIn("propose-premature", names)

    def test_old_trm_proposal_skill_removed(self) -> None:
        descriptor = self.loader.get_descriptor("trm_proposal")
        self.assertIsNone(descriptor)

    def test_amount_increase_skill_mentions_cost_optimization(self) -> None:
        detail = self.loader.get_skill_detail("propose-amount-increase")
        self.assertIsNotNone(detail)
        body_lower = detail.body_markdown.lower()
        self.assertIn("lowest", body_lower)
        self.assertTrue(
            "percentagerate" in body_lower or "percentage rate" in body_lower,
            "Skill body must reference percentageRate for cost ranking",
        )

    def test_amount_increase_skill_mentions_item_ranking(self) -> None:
        detail = self.loader.get_skill_detail("propose-amount-increase")
        self.assertIsNotNone(detail)
        body_lower = detail.body_markdown.lower()
        self.assertIn("item", body_lower)
        self.assertTrue(
            "ascending" in body_lower or "rank" in body_lower,
            "Skill body must describe item ranking order",
        )

    def test_amount_increase_guidance_mentions_cost_ranking(self) -> None:
        content = self.loader.get_reference_content(
            "propose-amount-increase", "scenarios.md"
        )
        self.assertIsNotNone(content)
        self.assertIn("Cost Ranking", content)


class SingleDealQueryGuidanceTests(unittest.TestCase):
    """Bug #10 — V4 single-deal follow-up tool teaching.

    These tests pin the SKILL guidance that prevents the J2 turn-2
    failure mode (LLM writing select=_CashFlow/Field, guessing orderby
    field names, calling unfiltered get_metadata_sap_self).
    """

    def setUp(self) -> None:
        self.loader = RuntimeSkillLoader()
        self.loader.load_skill_roots(
            [("proposal_local", APP_ROOT / "proposal" / "skills")]
        )
        detail = self.loader.get_skill_detail("propose-amount-increase")
        self.assertIsNotNone(detail)
        self.body = detail.body_markdown

    def test_skill_does_not_hardcode_expand_values(self) -> None:
        """Mapping of user intent → expand value must NOT be hardcoded.

        SAP backend may add new navigation properties (e.g. _Condition,
        _Rating, _AdditionalFlow). Hardcoding `_CashFlow` / `_MainFlow`
        in a mapping table forces SKILL updates whenever the schema
        evolves. Teach the discovery process instead.
        """
        forbidden_lines = [
            'expand="_CashFlow"',
            'expand="_MainFlow"',
            "expand=`_CashFlow`",
            "expand=`_MainFlow`",
        ]
        body_lower = self.body.lower()
        # Allowed: mentioning _CashFlow / _MainFlow as EXAMPLES inside
        # a discovery flow. Forbidden: presenting them as a fixed
        # intent→value mapping. We pin this by forbidding the literal
        # `expand="_CashFlow"` / `expand="_MainFlow"` outside an
        # explicit "example" / "worked example" / "discover" context.
        for forbidden in forbidden_lines:
            count = body_lower.count(forbidden.lower())
            self.assertLessEqual(
                count,
                1,
                f"Body contains hardcoded {forbidden!r} more than once "
                f"({count}). Suggests a fixed mapping table — teach "
                f"discovery via filtered metadata instead.",
            )

    def test_skill_teaches_filtered_metadata_discovery(self) -> None:
        """LLM must be told to call get_metadata_sap_self WITH entityName.

        J2 turn 2 root cause: LLM called get_metadata_sap_self() with
        no args → 365k chars EDMX → LLM mis-parsed → wrote bad select.
        SKILL must mandate the filtered form.
        """
        self.assertIn("entityName", self.body)
        self.assertTrue(
            "FinTransIntrstRateInstr_Type" in self.body
            or "InterestRateInstrument" in self.body,
            "SKILL must name the parent entity to filter metadata on",
        )

    def test_skill_warns_against_unfiltered_metadata(self) -> None:
        """Explicit warning that calling metadata without filter is bad."""
        body_lower = self.body.lower()
        has_warning = (
            ("do not call" in body_lower and "without args" in body_lower)
            or ("do not call" in body_lower and "without filter" in body_lower)
            or (
                "not call" in body_lower
                and "without" in body_lower
                and "entityname" in body_lower.replace("_", "")
            )
            or ("365k" in body_lower or "300k" in body_lower)
        )
        self.assertTrue(
            has_warning,
            "SKILL must warn against calling get_metadata_sap_self "
            "without entityName filter (turn 2 failure mode)",
        )

    def test_skill_forbids_path_into_navigation_property_in_select(self) -> None:
        """OData rule: select cannot path into a nav property.

        Turn 2 LLM wrote select=_CashFlow/FinancialTransaction → 400.
        """
        body_lower = self.body.lower()
        self.assertIn("select", body_lower)
        # The rule must be stated literally — pin a phrase that
        # captures it.
        has_rule = (
            "navigation property" in body_lower and "select" in body_lower
        ) and (
            "cannot" in body_lower
            or "do not" in body_lower
            or "illegal" in body_lower
            or "must not" in body_lower
        )
        self.assertTrue(
            has_rule,
            "SKILL must state that select cannot path into a navigation property",
        )

    def test_skill_forbids_guessing_orderby_field_names(self) -> None:
        """LLM guessed orderby='PaymentDate asc' → 400.

        SKILL must teach: do not guess orderby field names.
        """
        body_lower = self.body.lower()
        has_rule = "orderby" in body_lower and (
            "do not guess" in body_lower or "never guess" in body_lower
        )
        self.assertTrue(
            has_rule,
            "SKILL must forbid guessing orderby field names",
        )

    def test_skill_teaches_minimal_args_principle(self) -> None:
        """Pass only required keys + expand if needed."""
        body_lower = self.body.lower()
        has_rule = (
            "minimal" in body_lower
            or ("only" in body_lower and "required" in body_lower)
            or ("required keys" in body_lower)
        )
        self.assertTrue(
            has_rule,
            "SKILL must teach minimal-args principle for V4 single deal queries",
        )

    def test_skill_distinguishes_cash_flow_from_main_flow(self) -> None:
        """Turn 2: LLM substituted list_MainFlow when user asked cash flow.

        Cash flow ≠ main flow. SKILL must explicitly distinguish them.
        """
        body_lower = self.body.lower()
        self.assertIn("cash flow", body_lower)
        self.assertIn("main flow", body_lower)
        has_distinction = (
            "different" in body_lower
            or "subset" in body_lower
            or "do not substitute" in body_lower
            or "are not" in body_lower
        )
        self.assertTrue(
            has_distinction,
            "SKILL must explicitly distinguish cash flow vs main flow",
        )


if __name__ == "__main__":
    unittest.main()
