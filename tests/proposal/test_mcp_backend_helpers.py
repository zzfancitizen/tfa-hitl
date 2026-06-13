"""Unit tests for SKILL-reference source-of-truth constants in mcp_backend.

These constants (filters, orderby, field map, date formatter) are mirrored
into ``app/proposal/skills/*/references/*.md``. Tests here document the
expected output so that any drift between Python and markdown is caught
early.
"""

from __future__ import annotations

from app.proposal.utils.mcp_backend import (
    _AMOUNT_INCREASE_ORDERBY,
    _FIELD_MAP,
    _PREMATURE_ORDERBY,
    _build_amount_increase_filter,
    _build_premature_filter,
    _format_odata_date,
)


class TestOrderbyConstants:
    def test_amount_increase_orderby_ranks_by_lowest_rate_first(self) -> None:
        # H6: amount-increase is cost-optimization — primary key is lowest
        # estimated interest rate, longer remaining term as tiebreaker
        # (mirror of the premature pattern but asc/desc instead of desc/desc).
        assert (
            _AMOUNT_INCREASE_ORDERBY
            == "FinTransEstimatedInterestRate asc,TermEndDate desc"
        )

    def test_premature_orderby_ranks_by_highest_rate_first(self) -> None:
        # PR#14: rate is the primary sort (most expensive instrument first),
        # endTerm is the tiebreaker so longer-dated instruments win at equal
        # rate. Both desc; the previous "TermEndDate asc,...desc" form was
        # the bug fixed by main commit 160528e and independently corrected
        # in the MCP branch.
        assert (
            _PREMATURE_ORDERBY == "FinTransEstimatedInterestRate desc,TermEndDate desc"
        )


class TestFieldMap:
    def test_includes_15_canonical_business_fields(self) -> None:
        assert len(_FIELD_MAP) == 15

    def test_maps_sap_field_to_camelcase_business_name(self) -> None:
        assert _FIELD_MAP["FinancialTransaction"] == "financialTransactionNumber"
        assert _FIELD_MAP["FinTransEstimatedInterestRate"] == "estimatedInterestRate"
        assert _FIELD_MAP["TermStartDate"] == "startTerm"
        assert _FIELD_MAP["TermEndDate"] == "endTerm"


class TestFormatOdataDate:
    def test_converts_odata_epoch_to_iso_date(self) -> None:
        assert _format_odata_date("/Date(1735776000000)/") == "2025-01-02"

    def test_returns_empty_for_none(self) -> None:
        assert _format_odata_date(None) == ""

    def test_passes_through_non_odata_strings(self) -> None:
        assert _format_odata_date("2026-05-18") == "2026-05-18"


class TestAmountIncreaseFilter:
    def _filter(self, **overrides) -> str:
        kwargs: dict[str, str] = {
            "company_code": "1010",
            "product_type": "55A",
            "currency_code": "EUR",
            "payment_date": "2026-05-18",
        }
        kwargs.update(overrides)
        return _build_amount_increase_filter(**kwargs)

    def test_includes_company_code_clause(self) -> None:
        assert "CompanyCode eq '1010'" in self._filter()

    def test_includes_product_type_clause(self) -> None:
        assert "FinancialInstrumentProductType eq '55A'" in self._filter()

    def test_includes_currency_clause(self) -> None:
        assert "TransactionCurrency eq 'EUR'" in self._filter()

    def test_includes_term_end_date_with_odata_datetime_literal(self) -> None:
        assert "TermEndDate gt datetime'2026-05-18T00:00:00'" in self._filter()

    def test_includes_interest_categories_02_03_04(self) -> None:
        result = self._filter()
        assert "FinConditionInterestCategory eq '02'" in result
        assert "FinConditionInterestCategory eq '03'" in result
        assert "FinConditionInterestCategory eq '04'" in result

    def test_defaults_to_transaction_category_200(self) -> None:
        assert "FinInstrTransactionCategory eq '200'" in self._filter()

    def test_uses_transaction_type_when_provided(self) -> None:
        result = self._filter(transaction_type="100")
        assert "FinancialInstrTransactionType eq '100'" in result
        assert "FinInstrTransactionCategory eq '200'" not in result

    def test_includes_counterparty_when_provided(self) -> None:
        assert "Counterparty eq '10537001'" in self._filter(counterparty="10537001")


class TestPrematureFilter:
    def _filter(self, **overrides) -> str:
        kwargs: dict[str, str] = {
            "company_code": "1010",
            "product_type": "55A",
            "currency_code": "EUR",
            "payment_date": "2026-05-18",
        }
        kwargs.update(overrides)
        return _build_premature_filter(**kwargs)

    def test_includes_term_start_le_payment_date(self) -> None:
        assert "TermStartDate le datetime'2026-05-18T00:00:00'" in self._filter()

    def test_includes_term_end_gt_payment_date(self) -> None:
        # PR#14: gt (not ge) — instruments maturing exactly on the payment
        # date are excluded; premature only applies to currently-active
        # instruments, not those ending today.
        assert "TermEndDate gt datetime'2026-05-18T00:00:00'" in self._filter()
        assert "TermEndDate ge datetime'2026-05-18T00:00:00'" not in self._filter()

    def test_excludes_zero_amount(self) -> None:
        assert "AmountInTransactionCurrency ne 0" in self._filter()

    def test_currency_included_when_provided(self) -> None:
        result = self._filter(currency_code="EUR")
        assert "TransactionCurrency eq 'EUR'" in result
