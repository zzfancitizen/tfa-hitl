from __future__ import annotations


class TestTransformInstrumentDetails:
    def _transform(self, results: list[dict]) -> list[dict]:
        from app.changer.utils.odata_transform import transform_instrument_details

        return transform_instrument_details(results)

    def test_empty_results_returns_empty_list(self) -> None:
        assert self._transform([]) == []

    def test_single_result_extracts_company_code(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "1000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["company_code"] == "1000"

    def test_single_result_extracts_transaction_number(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "1000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["transaction_number"] == "FT-001"

    def test_extracts_main_flow_type_from_nested_expand(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["main_flow_type"] == "2000"

    def test_missing_main_flow_returns_empty_string(self) -> None:
        raw = [{"CompanyCode": "1000", "FinancialTransaction": "FT-001"}]
        result = self._transform(raw)
        assert result[0]["main_flow_type"] == ""

    def test_empty_main_flow_array_returns_empty_string(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [],
            }
        ]
        result = self._transform(raw)
        assert result[0]["main_flow_type"] == ""

    def test_multiple_results_transforms_all(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "1000"}],
            },
            {
                "CompanyCode": "2000",
                "FinancialTransaction": "FT-002",
                "_MainFlow": [{"FinTransFlowType": "3000"}],
            },
        ]
        result = self._transform(raw)
        assert len(result) == 2
        assert result[0]["company_code"] == "1000"
        assert result[1]["company_code"] == "2000"
        assert result[1]["main_flow_type"] == "3000"

    def test_missing_fields_default_to_empty_string(self) -> None:
        raw = [{}]
        result = self._transform(raw)
        assert result[0]["company_code"] == ""
        assert result[0]["transaction_number"] == ""
        assert result[0]["main_flow_type"] == ""
        assert result[0]["counterparty"] == ""
        assert result[0]["term_start"] == ""
        assert result[0]["term_end"] == ""
        assert result[0]["percentage_rate"] == ""

    def test_extracts_counterparty_from_field_map(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "Counterparty": "BP-100",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["counterparty"] == "BP-100"

    def test_extracts_term_dates_from_attribute(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
                "_Attribute": {
                    "TermStartDate": "2026-01-01",
                    "TermEndDate": "2027-01-01",
                },
            }
        ]
        result = self._transform(raw)
        assert result[0]["term_start"] == "2026-01-01"
        assert result[0]["term_end"] == "2027-01-01"

    def test_missing_attribute_defaults_empty(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["term_start"] == ""
        assert result[0]["term_end"] == ""

    def test_extracts_condition_rate(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
                "_Condition": [{"ConditionPercentageRate": "3.5"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["percentage_rate"] == "3.5"

    def test_condition_rate_handles_zero(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
                "_Condition": [{"ConditionPercentageRate": "0.0"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["percentage_rate"] == "0.0"

    def test_missing_condition_defaults_empty(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
            }
        ]
        result = self._transform(raw)
        assert result[0]["percentage_rate"] == ""

    def test_full_transform_includes_all_fields(self) -> None:
        raw = [
            {
                "CompanyCode": "1000",
                "FinancialTransaction": "FT-001",
                "Counterparty": "BP-200",
                "_MainFlow": [{"FinTransFlowType": "2000"}],
                "_Condition": [{"ConditionPercentageRate": "5.25"}],
                "_Attribute": {
                    "TermStartDate": "2025-06-01",
                    "TermEndDate": "2026-06-01",
                },
            }
        ]
        result = self._transform(raw)
        assert result[0]["company_code"] == "1000"
        assert result[0]["transaction_number"] == "FT-001"
        assert result[0]["counterparty"] == "BP-200"
        assert result[0]["main_flow_type"] == "2000"
        assert result[0]["term_start"] == "2025-06-01"
        assert result[0]["term_end"] == "2026-06-01"
        assert result[0]["percentage_rate"] == "5.25"


class TestTransformTransactionManageDetails:
    def _transform(self, results: list[dict]) -> list[dict]:
        from app.changer.utils.odata_transform import (
            transform_transaction_manage_details,
        )

        return transform_transaction_manage_details(results)

    def test_empty_results_returns_empty_list(self) -> None:
        assert self._transform([]) == []

    def test_extracts_company_code(self) -> None:
        raw = [{"CompanyCode": "1000", "FinancialTransaction": "FT-001"}]
        result = self._transform(raw)
        assert result[0]["company_code"] == "1000"

    def test_extracts_transaction_number(self) -> None:
        raw = [{"CompanyCode": "1000", "FinancialTransaction": "FT-001"}]
        result = self._transform(raw)
        assert result[0]["transaction_number"] == "FT-001"

    def test_extracts_payment_amount(self) -> None:
        raw = [{"AmountInTransactionCurrency": "500000.00"}]
        result = self._transform(raw)
        assert result[0]["payment_amount"] == "500000.00"

    def test_extracts_percentage_rate(self) -> None:
        raw = [{"ConditionPercentageRate": "3.50"}]
        result = self._transform(raw)
        assert result[0]["percentage_rate"] == "3.50"

    def test_extracts_payment_currency(self) -> None:
        raw = [{"TransactionCurrency": "EUR"}]
        result = self._transform(raw)
        assert result[0]["payment_currency"] == "EUR"

    def test_converts_v2_date_format(self) -> None:
        raw = [
            {
                "TermStartDate": "/Date(1672531200000)/",
                "TermEndDate": "/Date(1704067200000)/",
            }
        ]
        result = self._transform(raw)
        assert result[0]["term_start"] == "2023-01-01"
        assert result[0]["term_end"] == "2024-01-01"

    def test_passes_through_plain_date_strings(self) -> None:
        raw = [{"TermStartDate": "2026-01-01", "TermEndDate": "2027-01-01"}]
        result = self._transform(raw)
        assert result[0]["term_start"] == "2026-01-01"
        assert result[0]["term_end"] == "2027-01-01"

    def test_missing_fields_default_to_empty(self) -> None:
        raw = [{}]
        result = self._transform(raw)
        assert result[0]["company_code"] == ""
        assert result[0]["transaction_number"] == ""
        assert result[0]["payment_amount"] == ""
        assert result[0]["term_start"] == ""
        assert result[0]["term_end"] == ""
        assert result[0]["percentage_rate"] == ""
        assert result[0]["payment_currency"] == ""


class TestMergeInstrumentDetails:
    def _merge(
        self, v4: list[dict[str, str]], v2: list[dict[str, str]]
    ) -> list[dict[str, str]]:
        from app.changer.utils.odata_transform import merge_instrument_details

        return merge_instrument_details(v4, v2)

    def test_v2_fills_empty_v4_fields(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "",
                "payment_currency": "EUR",
                "main_flow_type": "2000",
                "term_start": "",
                "term_end": "",
                "percentage_rate": "",
            }
        ]
        v2 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "BP-100",
                "payment_amount": "500000.00",
                "term_start": "2026-01-01",
                "term_end": "2027-01-01",
                "percentage_rate": "3.50",
                "payment_currency": "EUR",
            }
        ]
        result = self._merge(v4, v2)
        assert result[0]["counterparty"] == "BP-100"
        assert result[0]["term_start"] == "2026-01-01"
        assert result[0]["term_end"] == "2027-01-01"
        assert result[0]["percentage_rate"] == "3.50"
        assert result[0]["payment_amount"] == "500000.00"

    def test_v2_does_not_overwrite_nonempty_v4_fields(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "BP-FROM-V4",
                "payment_currency": "USD",
                "main_flow_type": "2000",
                "term_start": "2025-06-01",
                "term_end": "2026-06-01",
                "percentage_rate": "4.00",
            }
        ]
        v2 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "BP-FROM-V2",
                "term_start": "2025-07-01",
                "term_end": "2026-07-01",
                "percentage_rate": "5.00",
                "nominal_amount_currency": "EUR",
            }
        ]
        result = self._merge(v4, v2)
        # v4 has non-empty values, so they should NOT be overwritten
        assert result[0]["counterparty"] == "BP-FROM-V4"
        assert result[0]["term_start"] == "2025-06-01"
        assert result[0]["percentage_rate"] == "4.00"

    def test_payment_currency_filled_from_v2(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "main_flow_type": "2000",
            }
        ]
        v2 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "payment_currency": "JPY",
            }
        ]
        result = self._merge(v4, v2)
        assert result[0]["payment_currency"] == "JPY"

    def test_no_matching_v2_returns_v4_as_is(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "",
                "main_flow_type": "2000",
            }
        ]
        result = self._merge(v4, [])
        assert result[0]["counterparty"] == ""
        assert result[0]["main_flow_type"] == "2000"

    def test_preserves_v4_only_fields(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "main_flow_type": "2000",
                "payment_currency": "EUR",
            }
        ]
        v2 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "payment_amount": "100000.00",
                "payment_currency": "EUR",
            }
        ]
        result = self._merge(v4, v2)
        assert result[0]["main_flow_type"] == "2000"

    def test_returns_new_list_without_mutating_inputs(self) -> None:
        v4 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "",
            }
        ]
        v2 = [
            {
                "company_code": "1000",
                "transaction_number": "FT-001",
                "counterparty": "BP-100",
                "payment_currency": "EUR",
            }
        ]
        original_v4 = dict(v4[0])
        result = self._merge(v4, v2)
        assert v4[0] == original_v4
        assert result is not v4
