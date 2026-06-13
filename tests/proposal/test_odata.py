from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.proposal.utils.odata import (
    ORDERBY,
    PREMATURE_ORDERBY,
    SELECT_FIELDS,
    ODataRequest,
    build_amount_increase_filter,
    build_amount_increase_path,
    build_premature_filter,
    build_premature_path,
)


class TestODataRequest:
    def test_is_frozen(self) -> None:
        req = ODataRequest(path="/foo", version="v2")
        with pytest.raises(ValidationError):
            req.path = "/bar"  # type: ignore[misc]

    def test_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            ODataRequest(path="/foo", version="v2", extra="bad")  # type: ignore[call-arg]

    def test_rejects_invalid_version(self) -> None:
        with pytest.raises(ValidationError):
            ODataRequest(path="/foo", version="v3")  # type: ignore[arg-type]


class TestDeadCodeRemoved:
    def test_old_configs_removed(self) -> None:
        import app.proposal.utils.odata as mod

        assert not hasattr(mod, "InterestConditionConfig")
        assert not hasattr(mod, "FIXED_RATE_CONFIG")
        assert not hasattr(mod, "VARIABLE_RATE_CONFIG")
        assert not hasattr(mod, "COMMON_SELECT_FIELDS")

    def test_old_functions_removed(self) -> None:
        import app.proposal.utils.odata as mod

        assert not hasattr(mod, "build_select_fields")
        assert not hasattr(mod, "build_fetch_deals_path")
        assert not hasattr(mod, "build_amount_increase_paths")


class TestBuildAmountIncreaseFilter:
    def test_includes_all_three_interest_categories(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
        )
        assert "FinConditionInterestCategory eq '02'" in result
        assert "FinConditionInterestCategory eq '03'" in result
        assert "FinConditionInterestCategory eq '04'" in result

    def test_basic_required_params(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
        )
        assert "CompanyCode eq '1000'" in result
        assert "FinancialInstrumentProductType eq '55A'" in result
        assert "TransactionCurrency eq 'EUR'" in result
        assert "TermEndDate gt datetime'2026-06-01T00:00:00'" in result
        assert "FinInstrTransactionCategory eq '200'" in result

    def test_no_interest_reference_filter(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
        )
        assert "InterestReference" not in result

    def test_no_single_category_code_filter(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
        )
        assert "FinConditionInterestCategory eq '02' or" in result

    def test_with_transaction_type(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
            transaction_type="100",
        )
        assert "FinancialInstrTransactionType eq '100'" in result
        assert "FinInstrTransactionCategory" not in result

    def test_with_counterparty(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
            counterparty="BP-100",
        )
        assert "Counterparty eq 'BP-100'" in result

    def test_status_filter_includes_all_active(self) -> None:
        result = build_amount_increase_filter(
            company_code="1000",
            product_type="FD",
            currency_code="EUR",
            payment_date="2026-03-15",
        )
        for status in ("0", "1", "2", "3", "4", "5", "6"):
            assert f"FinancialInstrumentStatus eq '{status}'" in result


class TestSelectAndOrderby:
    def test_select_includes_all_rate_fields(self) -> None:
        assert "ConditionPercentageRate" in SELECT_FIELDS
        assert "InterestMarkupMarkdownValue" in SELECT_FIELDS
        assert "InterestReference" in SELECT_FIELDS

    def test_select_includes_new_fields(self) -> None:
        assert "FinTransEstimatedInterestRate" in SELECT_FIELDS
        assert "FinConditionInterestCategory" in SELECT_FIELDS
        assert "FinCndnInterestCategoryName" in SELECT_FIELDS

    def test_select_includes_common_fields(self) -> None:
        for field in (
            "CompanyCode",
            "CompanyCodeName",
            "FinancialTransaction",
            "Counterparty",
            "BusinessPartnerName",
            "TermStartDate",
            "TermEndDate",
            "AmountInTransactionCurrency",
            "FinTransFlowNomAmtCrcy",
        ):
            assert field in SELECT_FIELDS, f"{field} missing"

    def test_orderby_uses_estimated_rate_asc(self) -> None:
        # H6: amount-increase orders by lowest rate (primary), longer term (tiebreaker)
        assert ORDERBY == "FinTransEstimatedInterestRate asc,TermEndDate desc"

    def test_premature_orderby_uses_estimated_rate_desc(self) -> None:
        assert (
            PREMATURE_ORDERBY == "FinTransEstimatedInterestRate desc,TermEndDate desc"
        )
        assert "TermEndDate asc" not in PREMATURE_ORDERBY


class TestBuildAmountIncreasePath:
    def test_returns_odata_v2_request(self) -> None:
        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert isinstance(result, ODataRequest)
        assert result.version == "v2"

    def test_path_contains_all_parts(self) -> None:
        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert "C_FINTRANSACTIONMANAGE_CDS" in result.path
        assert "P_KeyDate=datetime" in result.path
        assert "$select=" in result.path
        assert "$filter=" in result.path
        assert "$orderby=" in result.path
        assert "$top=10" in result.path

    def test_select_includes_all_fields(self) -> None:
        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert "ConditionPercentageRate" in result.path
        assert "InterestMarkupMarkdownValue" in result.path
        assert "InterestReference" in result.path
        assert "FinTransEstimatedInterestRate" in result.path
        assert "FinConditionInterestCategory" in result.path
        assert "FinCndnInterestCategoryName" in result.path

    def test_filter_includes_interest_categories(self) -> None:
        from urllib.parse import unquote

        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        assert "FinConditionInterestCategory eq '02'" in decoded
        assert "FinConditionInterestCategory eq '03'" in decoded
        assert "FinConditionInterestCategory eq '04'" in decoded

    def test_orderby_uses_estimated_interest_rate_asc(self) -> None:
        from urllib.parse import unquote

        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        assert "FinTransEstimatedInterestRate asc,TermEndDate desc" in decoded

    def test_passes_optional_params(self) -> None:
        from urllib.parse import unquote

        result = build_amount_increase_path(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
            transaction_type="100",
            counterparty="BP-100",
        )
        decoded = unquote(result.path)
        assert "FinancialInstrTransactionType eq '100'" in decoded
        assert "Counterparty eq 'BP-100'" in decoded


class TestBuildPrematureFilter:
    def test_includes_currency_clause_when_provided(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
        )
        assert "TransactionCurrency eq 'EUR'" in result

    def test_includes_all_standard_clauses(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
        )
        assert "CompanyCode eq '1000'" in result
        assert "FinancialInstrumentProductType eq '55A'" in result
        assert "TermStartDate le datetime'2026-06-01T00:00:00'" in result
        assert "TermEndDate gt datetime'2026-06-01T00:00:00'" in result
        assert "FinConditionInterestCategory eq '02'" in result

    def test_with_optional_params(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            transaction_type="200",
            counterparty="DEUBA",
        )
        assert "FinancialInstrTransactionType eq '200'" in result
        assert "Counterparty eq 'DEUBA'" in result

    def test_excludes_zero_amount_transactions(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
        )
        assert "AmountInTransactionCurrency ne 0" in result

    def test_zero_amount_clause_present_with_optional_params(self) -> None:
        for kwargs in [
            {"counterparty": "DEUBA"},
            {"transaction_type": "200"},
            {
                "currency_code": "EUR",
                "counterparty": "DEUBA",
                "transaction_type": "200",
            },
        ]:
            result = build_premature_filter(
                company_code="1000",
                product_type="55A",
                currency_code=kwargs.pop("currency_code", "EUR"),
                payment_date="2026-06-01",
                **kwargs,
            )
            assert "AmountInTransactionCurrency ne 0" in result, (
                f"Clause missing when optional params={kwargs}"
            )

    def test_uses_gt_not_ge_for_term_end(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
        )
        assert "TermEndDate gt" in result
        assert "TermEndDate ge" not in result

    def test_term_end_is_exclusive_upper_bound(self) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-15",
        )
        assert "TermEndDate gt datetime'2026-06-15T00:00:00'" in result
        assert "TermEndDate ge datetime'2026-06-15T00:00:00'" not in result

    @pytest.mark.parametrize(
        "payment_date",
        [
            "2025-06-01",  # various payment dates exercise the clause template
            "2026-01-15",
            "2026-12-31",
        ],
    )
    def test_term_window_filter_clauses(
        self,
        payment_date: str,
    ) -> None:
        result = build_premature_filter(
            company_code="1000",
            product_type="55A",
            currency_code="EUR",
            payment_date=payment_date,
        )
        assert f"TermStartDate le datetime'{payment_date}T00:00:00'" in result
        assert f"TermEndDate gt datetime'{payment_date}T00:00:00'" in result


class TestBuildPrematurePath:
    def test_returns_odata_v2_request(self) -> None:
        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert isinstance(result, ODataRequest)
        assert result.version == "v2"

    def test_path_contains_all_parts(self) -> None:
        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert "C_FINTRANSACTIONMANAGE_CDS" in result.path
        assert "P_KeyDate=datetime" in result.path
        assert "$select=" in result.path
        assert "$filter=" in result.path
        assert "$orderby=" in result.path
        assert "$top=10" in result.path

    def test_uses_same_select_fields(self) -> None:
        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        assert "ConditionPercentageRate" in result.path
        assert "InterestMarkupMarkdownValue" in result.path
        assert "FinTransEstimatedInterestRate" in result.path
        assert "FinConditionInterestCategory" in result.path
        assert "FinCndnInterestCategoryName" in result.path

    def test_filter_includes_payment_date(self) -> None:
        from urllib.parse import unquote

        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        assert "TermStartDate le datetime'2026-06-01T00:00:00'" in decoded
        assert "TermEndDate gt datetime'2026-06-01T00:00:00'" in decoded

    def test_filter_includes_interest_categories(self) -> None:
        from urllib.parse import unquote

        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        assert "FinConditionInterestCategory eq '02'" in decoded
        assert "FinConditionInterestCategory eq '03'" in decoded
        assert "FinConditionInterestCategory eq '04'" in decoded

    def test_orderby_uses_estimated_rate_desc(self) -> None:
        from urllib.parse import unquote

        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        assert "FinTransEstimatedInterestRate desc,TermEndDate desc" in decoded

    def test_passes_optional_params(self) -> None:
        from urllib.parse import unquote

        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
            transaction_type="200",
            counterparty="DEUBA",
        )
        decoded = unquote(result.path)
        assert "FinancialInstrTransactionType eq '200'" in decoded
        assert "Counterparty eq 'DEUBA'" in decoded

    def test_currency_clause_always_present(self) -> None:
        from urllib.parse import unquote

        result = build_premature_path(
            company_code="0001",
            product_type="55A",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-04-27",
        )
        decoded = unquote(result.path)
        filter_part = decoded.split("$filter=")[1].split("&")[0]
        assert "TransactionCurrency eq 'EUR'" in filter_part
        assert "TermEndDate gt datetime'2026-06-01T00:00:00'" in decoded

    def test_empty_currency_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="currency_code"):
            build_premature_filter(
                company_code="0001",
                product_type="55A",
                currency_code="",
                payment_date="2026-06-01",
            )
