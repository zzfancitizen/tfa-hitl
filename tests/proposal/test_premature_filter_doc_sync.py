"""Contract test: premature filter constants must stay in sync across files.

Per ``app/proposal/utils/mcp_backend.py`` module docstring (commit cb246e0):
    ``_FIELD_MAP``, ``_AMOUNT_INCREASE_ORDERBY``, ``_PREMATURE_ORDERBY``,
    ``_build_amount_increase_filter``, ``_build_premature_filter`` are kept
    and **must stay in sync with skills/*/references/*.md**.

This test enforces that contract by extracting the canonical values from the
mcp_backend module and asserting they match what appears in the LLM-facing
SKILL reference markdown (which is what the LLM actually reads to construct
MCP tool calls). It also asserts the OData rollback path
(``app/proposal/utils/odata.py``) carries the same values.

Failure modes this prevents:
- A future bugfix lands in ``mcp_backend.py`` but the SKILL ref isn't updated
  → LLM constructs the wrong filter → silent regression in production.
- A future bugfix lands in the SKILL ref but ``mcp_backend.py``'s helper
  functions diverge → response_builder transformations drift → silent bugs.
- DATA_ACCESS_PLUGIN=odata rollback path silently regresses while MCP path
  is fixed → the rollback safety net is broken without anyone noticing.
"""

from __future__ import annotations

import unittest
from pathlib import Path


_REPO_ROOT = Path(__file__).resolve().parents[2]
_SKILL_REF_DIR = (
    _REPO_ROOT / "app" / "proposal" / "skills" / "propose-premature" / "references"
)
_SKILL_DIR = _REPO_ROOT / "app" / "proposal" / "skills" / "propose-premature"


class PrematureOrderbyContractTests(unittest.TestCase):
    """``_PREMATURE_ORDERBY`` constant ↔ MCP request template ↔ OData fallback."""

    EXPECTED_ORDERBY = "FinTransEstimatedInterestRate desc,TermEndDate desc"

    def test_mcp_backend_constant_is_canonical(self) -> None:
        """``app/proposal/utils/mcp_backend.py::_PREMATURE_ORDERBY`` is the source of truth."""
        from app.proposal.utils.mcp_backend import _PREMATURE_ORDERBY

        self.assertEqual(_PREMATURE_ORDERBY, self.EXPECTED_ORDERBY)

    def test_odata_rollback_constant_matches(self) -> None:
        """The OData rollback path constant must equal the MCP-side canonical value."""
        from app.proposal.utils.mcp_backend import _PREMATURE_ORDERBY
        from app.proposal.utils.odata import PREMATURE_ORDERBY

        self.assertEqual(
            PREMATURE_ORDERBY,
            _PREMATURE_ORDERBY,
            msg=(
                "OData rollback path (DATA_ACCESS_PLUGIN=odata) must use the "
                "same orderby as the MCP path. PR#14 fixed this in main; the "
                "MCP branch must mirror the fix on both code paths."
            ),
        )

    def test_mcp_request_template_md_documents_orderby_table_row(self) -> None:
        """``mcp_request_template.md`` table row tells the LLM the literal orderby."""
        text = (_SKILL_REF_DIR / "mcp_request_template.md").read_text(encoding="utf-8")
        # Table row form: | `orderby` | (literal string, do not modify) | `<value>` |
        expected_table_cell = f"`{self.EXPECTED_ORDERBY}`"
        self.assertIn(
            expected_table_cell,
            text,
            msg=(
                "mcp_request_template.md must show the canonical orderby in "
                "its arguments table. Update the table cell to keep the LLM "
                "in sync with _PREMATURE_ORDERBY."
            ),
        )

    def test_mcp_request_template_md_worked_example_uses_orderby(self) -> None:
        """The worked-example JSON block must use the canonical orderby string."""
        text = (_SKILL_REF_DIR / "mcp_request_template.md").read_text(encoding="utf-8")
        # JSON form: "orderby": "<value>",
        expected_json = f'"orderby": "{self.EXPECTED_ORDERBY}"'
        self.assertIn(
            expected_json,
            text,
            msg=(
                "mcp_request_template.md worked-example uses an out-of-date "
                "orderby value. The LLM may copy the wrong value verbatim."
            ),
        )


class PrematureTermEndDateOperatorContractTests(unittest.TestCase):
    """``TermEndDate`` operator must be ``gt`` (not ``ge``) — PR#14 fix."""

    def test_no_term_end_date_ge_in_skill_refs(self) -> None:
        """Scan all SKILL refs + SKILL.md: zero ``TermEndDate ge`` survivals."""
        offending: list[tuple[str, int, str]] = []
        for md_path in [
            _SKILL_DIR / "SKILL.md",
            *(_SKILL_REF_DIR.glob("*.md")),
        ]:
            text = md_path.read_text(encoding="utf-8")
            for idx, line in enumerate(text.splitlines(), start=1):
                # Match ``TermEndDate ge`` followed by a non-letter char so we
                # don't accidentally hit a hypothetical ``geSomething``.
                if "TermEndDate ge " in line or line.endswith("TermEndDate ge"):
                    offending.append((str(md_path.name), idx, line.strip()))
        self.assertEqual(
            offending,
            [],
            msg=(
                "PR#14 requires premature filter to use TermEndDate gt (not ge) "
                "so instruments maturing exactly on the payment date are "
                "excluded. Offenders:\n"
                + "\n".join(
                    f"  {name} line {ln}: {snippet}" for name, ln, snippet in offending
                )
            ),
        )

    def test_mcp_backend_premature_filter_uses_gt(self) -> None:
        """The Python helper ``_build_premature_filter`` produces ``TermEndDate gt``."""
        from app.proposal.utils.mcp_backend import _build_premature_filter

        result = _build_premature_filter(
            company_code="1010",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-05-18",
            transaction_type="200",
            counterparty="",
        )
        self.assertIn("TermEndDate gt datetime", result)
        self.assertNotIn("TermEndDate ge datetime", result)

    def test_odata_premature_filter_uses_gt(self) -> None:
        """The OData rollback ``build_premature_filter`` also uses ``gt``."""
        from app.proposal.utils.odata import build_premature_filter

        result = build_premature_filter(
            company_code="1010",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-05-18",
            transaction_type="200",
            counterparty="",
        )
        self.assertIn("TermEndDate gt datetime", result)
        self.assertNotIn("TermEndDate ge datetime", result)


class MandatoryUserInputsContractTests(unittest.TestCase):
    """SKILL must instruct LLM to require company_code / product_type / currency_code / payment_date.

    PR#14 #5 ported: instead of enforcing in a deleted ``fetch_deals`` tool
    factory, we require the SKILL prompt layer to gate on these fields and
    return ``status: "awaiting_input"`` if any is missing.
    """

    REQUIRED_FIELDS = ("company_code", "product_type", "currency_code", "payment_date")

    def test_skill_md_mentions_mandatory_validation(self) -> None:
        text = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("mandatory", text.lower())
        self.assertIn("awaiting_input", text)

    def test_mcp_request_template_lists_each_required_field(self) -> None:
        text = (_SKILL_REF_DIR / "mcp_request_template.md").read_text(encoding="utf-8")
        for field in self.REQUIRED_FIELDS:
            self.assertIn(
                field,
                text,
                msg=(
                    f"mcp_request_template.md must mention required field "
                    f"'{field}' so the LLM is reminded to gate on it."
                ),
            )


class PrematureTiebreakerDirectionContractTests(unittest.TestCase):
    """Tiebreaker prose in SKILL refs must match the canonical orderby direction.

    The canonical orderby is ``FinTransEstimatedInterestRate desc,TermEndDate desc``
    — at equal rates, the **later** ``TermEndDate`` (longer remaining term) wins.
    Any LLM-facing reference that says "shorter remaining term wins" or
    "endTerm closer to today wins" contradicts the OData query and will cause
    the LLM to misexplain ties to the user.

    Files scanned:
    - app/proposal/skills/propose-premature/SKILL.md and references/*.md
    - app/common/skills/business-cases/references/premature.md (cross-skill ref
      that was missed by the original sweep — see review M6 / H3)
    """

    FORBIDDEN_PHRASES = (
        "shorter remaining term",
        "endTerm closer to today",
        "closer to today wins",
    )

    def _md_files_to_scan(self) -> list[Path]:
        files = [_SKILL_DIR / "SKILL.md", *_SKILL_REF_DIR.glob("*.md")]
        common_ref = (
            _REPO_ROOT
            / "app"
            / "common"
            / "skills"
            / "business-cases"
            / "references"
            / "premature.md"
        )
        if common_ref.exists():
            files.append(common_ref)
        return files

    def test_no_shorter_remaining_term_phrase_in_any_skill_ref(self) -> None:
        offending: list[tuple[str, int, str]] = []
        for md_path in self._md_files_to_scan():
            text = md_path.read_text(encoding="utf-8")
            for idx, line in enumerate(text.splitlines(), start=1):
                lowered = line.lower()
                for phrase in self.FORBIDDEN_PHRASES:
                    if phrase in lowered:
                        offending.append((md_path.name, idx, line.strip()))
                        break
        self.assertEqual(
            offending,
            [],
            msg=(
                "PR#14 mandates orderby 'FinTransEstimatedInterestRate desc,"
                "TermEndDate desc' — at equal rates, later endTerm (longer "
                "remaining term) wins. Any LLM-facing doc that says the "
                "opposite contradicts the query the LLM produces. Offenders:\n"
                + "\n".join(
                    f"  {name} line {ln}: {snippet}" for name, ln, snippet in offending
                )
            ),
        )

    def test_at_least_one_skill_ref_explains_correct_direction(self) -> None:
        """Positive control: somewhere in the SKILL refs the correct rule is stated."""
        target_phrases = (
            "longer remaining term",
            "later endterm",
            "termenddate desc",
        )
        for md_path in self._md_files_to_scan():
            lowered = md_path.read_text(encoding="utf-8").lower()
            if any(p in lowered for p in target_phrases):
                return
        self.fail(
            "No SKILL ref explains the canonical tiebreaker direction. "
            "At least one of: 'longer remaining term', 'later endTerm', "
            "'TermEndDate desc' should appear in the propose-premature "
            "or shared business-cases premature documentation."
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
