"""Contract test: amount-increase filter constants must stay in sync across files.

Mirrors ``tests/proposal/test_premature_filter_doc_sync.py``. Per the
``app/proposal/utils/mcp_backend.py`` module docstring:
    ``_FIELD_MAP``, ``_AMOUNT_INCREASE_ORDERBY``, ``_PREMATURE_ORDERBY``,
    ``_build_amount_increase_filter``, ``_build_premature_filter`` are kept
    and **must stay in sync with skills/*/references/*.md**.

Review H6 (2026-06-12): the canonical orderby for amount-increase is
``FinTransEstimatedInterestRate asc,TermEndDate desc`` — lowest rate first,
longer remaining term as tiebreaker. The previous code value
(``TermEndDate asc,FinTransEstimatedInterestRate asc``) inverted the
business intent, while ``scenarios.md`` and ``amount_increase.md`` already
described the correct rate-first ranking. This test now pins the canonical
contract on every code + doc surface.
"""

from __future__ import annotations

import unittest
from pathlib import Path


_REPO_ROOT = Path(__file__).resolve().parents[2]
_SKILL_REF_DIR = (
    _REPO_ROOT
    / "app"
    / "proposal"
    / "skills"
    / "propose-amount-increase"
    / "references"
)
_SKILL_DIR = _REPO_ROOT / "app" / "proposal" / "skills" / "propose-amount-increase"
_BUSINESS_CASES_REF = (
    _REPO_ROOT
    / "app"
    / "common"
    / "skills"
    / "business-cases"
    / "references"
    / "amount_increase.md"
)


class AmountIncreaseOrderbyContractTests(unittest.TestCase):
    """``_AMOUNT_INCREASE_ORDERBY`` constant ↔ MCP request template ↔ OData fallback."""

    EXPECTED_ORDERBY = "FinTransEstimatedInterestRate asc,TermEndDate desc"

    def test_mcp_backend_constant_is_canonical(self) -> None:
        """``app/proposal/utils/mcp_backend.py::_AMOUNT_INCREASE_ORDERBY`` is the source of truth."""
        from app.proposal.utils.mcp_backend import _AMOUNT_INCREASE_ORDERBY

        self.assertEqual(_AMOUNT_INCREASE_ORDERBY, self.EXPECTED_ORDERBY)

    def test_odata_constant_matches(self) -> None:
        """The OData path constant must equal the MCP-side canonical value."""
        from app.proposal.utils.mcp_backend import _AMOUNT_INCREASE_ORDERBY
        from app.proposal.utils.odata import ORDERBY

        self.assertEqual(
            ORDERBY,
            _AMOUNT_INCREASE_ORDERBY,
            msg=(
                "OData path (DATA_ACCESS_PLUGIN=odata) must use the same "
                "orderby as the MCP path. See review H6."
            ),
        )

    def test_mcp_request_template_md_documents_orderby_table_row(self) -> None:
        """``mcp_request_template.md`` table row tells the LLM the literal orderby."""
        text = (_SKILL_REF_DIR / "mcp_request_template.md").read_text(encoding="utf-8")
        expected_table_cell = f"`{self.EXPECTED_ORDERBY}`"
        self.assertIn(
            expected_table_cell,
            text,
            msg=(
                "mcp_request_template.md must show the canonical orderby in "
                "its arguments table. Update the table cell to keep the LLM "
                "in sync with _AMOUNT_INCREASE_ORDERBY."
            ),
        )

    def test_mcp_request_template_md_worked_example_uses_orderby(self) -> None:
        """The worked-example JSON block must use the canonical orderby string."""
        text = (_SKILL_REF_DIR / "mcp_request_template.md").read_text(encoding="utf-8")
        expected_json = f'"orderby": "{self.EXPECTED_ORDERBY}"'
        self.assertIn(
            expected_json,
            text,
            msg=(
                "mcp_request_template.md worked-example uses an out-of-date "
                "orderby value. The LLM may copy the wrong value verbatim."
            ),
        )


class AmountIncreaseRankingDirectionContractTests(unittest.TestCase):
    """LLM-facing prose must match the canonical (rate-first) ranking.

    Canonical contract (review H6):
    - Primary: ``FinTransEstimatedInterestRate asc`` — lowest rate first
      (cost optimization, the business goal of amount-increase).
    - Tiebreaker: ``TermEndDate desc`` — longer remaining term wins.

    Any LLM-facing reference that frames amount-increase as
    "earliest-maturity-first" or "shorter remaining term wins" contradicts
    the canonical query and will produce misleading rationale to the user.
    """

    FORBIDDEN_PHRASES = (
        "earliest-maturity",
        "earliest maturity",
        "shorter remaining term",
        "endterm closer to today",
        "closer to today wins",
    )

    def _md_files_to_scan(self) -> list[Path]:
        files = [_SKILL_DIR / "SKILL.md", *_SKILL_REF_DIR.glob("*.md")]
        if _BUSINESS_CASES_REF.exists():
            files.append(_BUSINESS_CASES_REF)
        return files

    def test_no_earliest_maturity_phrasing_in_any_skill_ref(self) -> None:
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
                "Amount-increase canonical orderby is "
                "'FinTransEstimatedInterestRate asc,TermEndDate desc' — "
                "lowest rate first, longer remaining term as tiebreaker. "
                "Any LLM-facing doc that frames it as 'earliest maturity' "
                "or 'shorter remaining term' contradicts the query. "
                "Offenders:\n"
                + "\n".join(
                    f"  {name} line {ln}: {snippet}" for name, ln, snippet in offending
                )
            ),
        )

    def test_at_least_one_skill_ref_explains_correct_direction(self) -> None:
        """Positive control: somewhere in the SKILL refs the correct rule is stated."""
        target_phrases = (
            "lowest rate",
            "lowest percentage rate",
            "longer remaining term",
            "later endterm",
            "termenddate desc",
        )
        for md_path in self._md_files_to_scan():
            lowered = md_path.read_text(encoding="utf-8").lower()
            if any(p in lowered for p in target_phrases):
                return
        self.fail(
            "No SKILL ref explains the canonical amount-increase ranking. "
            "At least one of: 'lowest rate', 'longer remaining term', "
            "'TermEndDate desc' should appear in the propose-amount-increase "
            "or shared business-cases amount_increase documentation."
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
