from __future__ import annotations

from urllib.parse import unquote


class TestBuildInstrumentDetailsPath:
    def _build(self, **kwargs: str) -> str:
        from app.changer.utils.odata import build_fetch_instrument_details_path

        defaults = {"company_code": "1000", "financial_transaction": "FT-001"}
        return build_fetch_instrument_details_path(**{**defaults, **kwargs})

    def test_returns_correct_base_path(self) -> None:
        path = self._build()
        assert "/api_fintransintrstrateinstr/" in path
        assert "/InterestRateInstrument" in path

    def test_includes_expand_with_main_flow(self) -> None:
        path = self._build()
        decoded = unquote(path)
        assert "$expand=" in path
        assert "_MainFlow" in decoded

    def test_includes_expand_with_condition(self) -> None:
        decoded = unquote(self._build())
        assert "_Condition" in decoded

    def test_includes_expand_with_attribute(self) -> None:
        decoded = unquote(self._build())
        assert "_Attribute" in decoded

    def test_includes_select_with_counterparty(self) -> None:
        path = self._build()
        assert "$select=" in path
        select_start = path.index("$select=") + len("$select=")
        if "&" in path[select_start:]:
            select_value = path[select_start : path.index("&", select_start)]
        else:
            select_value = path[select_start:]
        assert "Counterparty" in select_value
        assert "CompanyCode" in select_value
        assert "FinancialTransaction" in select_value

    def test_includes_filter_with_company_code(self) -> None:
        path = self._build(company_code="1000")
        decoded = unquote(path)
        assert "CompanyCode eq '1000'" in decoded

    def test_includes_filter_with_financial_transaction(self) -> None:
        path = self._build(financial_transaction="FT-001")
        decoded = unquote(path)
        assert "FinancialTransaction eq 'FT-001'" in decoded

    def test_url_encodes_expand(self) -> None:
        path = self._build()
        expand_start = path.index("$expand=") + len("$expand=")
        if "&" in path[expand_start:]:
            expand_value = path[expand_start : path.index("&", expand_start)]
        else:
            expand_value = path[expand_start:]
        assert ";" not in expand_value or "%3B" in expand_value

    def test_url_encodes_filter(self) -> None:
        path = self._build()
        assert "$filter=" in path
        filter_start = path.index("$filter=") + len("$filter=")
        if "&" in path[filter_start:]:
            filter_value = path[filter_start : path.index("&", filter_start)]
        else:
            filter_value = path[filter_start:]
        assert " " not in filter_value

    def test_select_is_not_url_encoded(self) -> None:
        from urllib.parse import parse_qs, urlparse

        from app.changer.utils.odata import build_fetch_instrument_details_path

        path = build_fetch_instrument_details_path(
            company_code="1000", financial_transaction="FT-001"
        )
        parsed = urlparse(path)
        qs = parse_qs(parsed.query, keep_blank_values=True)
        select_value = qs.get("$select", [""])[0]
        assert "CompanyCode" in select_value
        assert "FinancialTransaction" in select_value
        assert "Counterparty" in select_value


class TestBuildInstrumentFilter:
    def _build(self, **kwargs: str) -> str:
        from app.changer.utils.odata import build_instrument_filter

        defaults = {"company_code": "1000", "financial_transaction": "FT-001"}
        return build_instrument_filter(**{**defaults, **kwargs})

    def test_contains_company_code_clause(self) -> None:
        result = self._build(company_code="2000")
        assert "CompanyCode eq '2000'" in result

    def test_contains_financial_transaction_clause(self) -> None:
        result = self._build(financial_transaction="FT-999")
        assert "FinancialTransaction eq 'FT-999'" in result

    def test_clauses_joined_with_and(self) -> None:
        result = self._build()
        assert " and " in result


class TestBuildChangeMainFlowPath:
    def _build(self, **kwargs: str) -> str:
        from app.changer.utils.odata import build_change_main_flow_path

        defaults = {"company_code": "1000", "financial_transaction": "FT-001"}
        return build_change_main_flow_path(**{**defaults, **kwargs})

    def test_returns_correct_base_path(self) -> None:
        path = self._build()
        assert "/api_fintransintrstrateinstr/" in path
        assert "/InterestRateInstrument" in path

    def test_includes_company_code_as_path_segment(self) -> None:
        path = self._build(company_code="2000")
        assert "/2000/" in path

    def test_includes_financial_transaction_as_path_segment(self) -> None:
        path = self._build(financial_transaction="FT-999")
        assert "/FT-999/" in path

    def test_ends_with_main_flow_segment(self) -> None:
        path = self._build()
        assert path.endswith("/_MainFlow")

    def test_key_uses_slash_separated_segments(self) -> None:
        path = self._build(company_code="1000", financial_transaction="FT-001")
        assert "/1000/FT-001/_MainFlow" in path

    def test_no_query_parameters(self) -> None:
        path = self._build()
        assert "?" not in path


class TestBuildChangeMainFlowBody:
    def _build(self, **kwargs: str) -> dict[str, str | float]:
        from app.changer.utils.odata import build_change_main_flow_body

        defaults = {
            "flow_type": "2100",
            "payment_date": "2026-06-15",
            "payt_amt": "500000.00",
            "currency_code": "EUR",
        }
        return build_change_main_flow_body(**{**defaults, **kwargs})

    def test_contains_flow_type_field(self) -> None:
        body = self._build(flow_type="2100")
        assert body["FinTransFlowType"] == "2100"

    def test_contains_payment_date_field(self) -> None:
        body = self._build(payment_date="2026-06-15")
        assert body["FinTransFlowPaymentDate"] == "2026-06-15"

    def test_contains_payment_amount_as_float(self) -> None:
        body = self._build(payt_amt="500000.00")
        assert body["FinTransFlowPaytAmt"] == 500000.00
        assert isinstance(body["FinTransFlowPaytAmt"], float)

    def test_contains_currency_field(self) -> None:
        body = self._build(currency_code="USD")
        assert body["FinTransFlowPaytAmtCrcy"] == "USD"

    def test_calculation_date_equals_payment_date(self) -> None:
        body = self._build(payment_date="2026-12-31")
        assert body["FinTransFlowCalculationDate"] == "2026-12-31"

    def test_returns_exactly_five_keys(self) -> None:
        body = self._build()
        assert len(body) == 5


class TestBuildTerminateInstrumentBody:
    def _build(self, **kwargs: str) -> dict[str, str | float]:
        from app.changer.utils.odata import build_terminate_instrument_body

        defaults = {"payment_date": "2026-06-15"}
        return build_terminate_instrument_body(**{**defaults, **kwargs})

    def test_contains_termination_date_field(self) -> None:
        body = self._build(payment_date="2026-06-15")
        assert body["FinTransactionTerminationDate"] == "2026-06-15"

    def test_rejects_invalid_date(self) -> None:
        import pytest

        with pytest.raises(ValueError, match="payment_date"):
            self._build(payment_date="not-a-date")

    def test_rejects_empty_date(self) -> None:
        import pytest

        with pytest.raises(ValueError, match="payment_date"):
            self._build(payment_date="")


class TestBuildFetchTransactionManagePath:
    def _build(self, **kwargs: str) -> str:
        from app.changer.utils.odata import build_fetch_transaction_manage_path

        defaults = {
            "company_code": "1000",
            "financial_transaction": "FT-001",
            "key_date": "2026-04-11",
        }
        return build_fetch_transaction_manage_path(**{**defaults, **kwargs})

    def test_returns_correct_base_path(self) -> None:
        path = self._build()
        assert "/C_FINTRANSACTIONMANAGE_CDS/C_FinTransactionManage" in path

    def test_includes_key_date_parameter(self) -> None:
        decoded = unquote(self._build(key_date="2026-04-11"))
        assert "P_KeyDate=datetime'2026-04-11T00:00:00'" in decoded

    def test_includes_results_segment(self) -> None:
        path = self._build()
        assert "/Results" in path

    def test_includes_select_with_expected_fields(self) -> None:
        path = self._build()
        assert "CompanyCode" in path
        assert "FinancialTransaction" in path
        assert "Counterparty" in path
        assert "TermStartDate" in path
        assert "TermEndDate" in path
        assert "ConditionPercentageRate" in path
        assert "AmountInTransactionCurrency" in path
        assert "TransactionCurrency" in path

    def test_includes_filter_with_company_code(self) -> None:
        decoded = unquote(self._build(company_code="2000"))
        assert "CompanyCode eq '2000'" in decoded

    def test_includes_filter_with_financial_transaction(self) -> None:
        decoded = unquote(self._build(financial_transaction="FT-999"))
        assert "FinancialTransaction eq 'FT-999'" in decoded

    def test_rejects_invalid_company_code(self) -> None:
        import pytest

        with pytest.raises(ValueError, match="company_code"):
            self._build(company_code="invalid code!")

    def test_rejects_invalid_key_date(self) -> None:
        import pytest

        with pytest.raises(ValueError, match="key_date"):
            self._build(key_date="not-a-date")
