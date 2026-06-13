from __future__ import annotations

from app.proposal.utils.odata_transform import (
    RATE_FIELD_MAP,
    _format_odata_date,
    transform_odata_deals,
)


class TestTransformOdataDeals:
    def test_empty_results_returns_empty_list(self) -> None:
        assert transform_odata_deals([]) == []

    def test_single_result_maps_all_fields(self) -> None:
        raw = {
            "CompanyCode": "1000",
            "CompanyCodeName": "Test Corp",
            "FinancialTransaction": "FT-001",
            "Counterparty": "BP-100",
            "BusinessPartnerName": "Bank AG",
            "TermStartDate": "/Date(1672531200000)/",
            "TermEndDate": "/Date(1703980800000)/",
            "ConditionPercentageRate": "3.50",
            "InterestMarkupMarkdownValue": "",
            "InterestReference": "",
            "FinTransEstimatedInterestRate": "3.50",
            "FinConditionInterestCategory": "02",
            "FinCndnInterestCategoryName": "Fixed Rate",
            "AmountInTransactionCurrency": "1000000.00",
            "FinTransFlowNomAmtCrcy": "EUR",
        }
        result = transform_odata_deals([raw])
        assert len(result) == 1
        deal = result[0]
        assert deal["companyCode"] == "1000"
        assert deal["companyCodeName"] == "Test Corp"
        assert deal["financialTransactionNumber"] == "FT-001"
        assert deal["counterparty"] == "BP-100"
        assert deal["counterpartyName"] == "Bank AG"
        assert deal["percentageRate"] == "3.50"
        assert deal["estimatedInterestRate"] == "3.50"
        assert deal["interestCategory"] == "02"
        assert deal["amountInTransactionCurrency"] == "1000000.00"
        assert deal["nominalAmountCurrency"] == "EUR"

    def test_item_is_one_based_int(self) -> None:
        result = transform_odata_deals([{"CompanyCode": "1000"}])
        assert result[0]["item"] == 1

    def test_multiple_results_have_sequential_int_items(self) -> None:
        raw_items = [
            {"CompanyCode": "1000"},
            {"CompanyCode": "2000"},
            {"CompanyCode": "3000"},
        ]
        result = transform_odata_deals(raw_items)
        assert [r["item"] for r in result] == [1, 2, 3]

    def test_missing_fields_default_to_empty_string(self) -> None:
        result = transform_odata_deals([{"CompanyCode": "1000"}])
        deal = result[0]
        assert deal["counterparty"] == ""
        assert deal["counterpartyName"] == ""


class TestDeadFieldMapsRemoved:
    def test_old_field_maps_removed(self) -> None:
        import app.proposal.utils.odata_transform as mod

        assert not hasattr(mod, "FIXED_RATE_FIELD_MAP")
        assert not hasattr(mod, "VARIABLE_RATE_FIELD_MAP")


class TestFormatOdataDate:
    def test_epoch_format_converts_to_iso_date(self) -> None:
        assert _format_odata_date("/Date(1234567890000)/") == "2009-02-13"

    def test_plain_string_passes_through(self) -> None:
        assert _format_odata_date("2026-03-15") == "2026-03-15"

    def test_non_string_converts_to_string(self) -> None:
        assert _format_odata_date(12345) == "12345"

    def test_none_returns_empty_string(self) -> None:
        assert _format_odata_date(None) == ""


class TestFormatV4Date:
    def test_iso_date_passes_through(self) -> None:
        from app.proposal.utils.odata_transform import _format_v4_date

        assert _format_v4_date("2026-03-15") == "2026-03-15"

    def test_none_returns_empty_string(self) -> None:
        from app.proposal.utils.odata_transform import _format_v4_date

        assert _format_v4_date(None) == ""


class TestTransformWithVersion:
    def test_v4_uses_iso_dates_directly(self) -> None:
        raw = {
            "CompanyCode": "1000",
            "TermStartDate": "2026-01-01",
            "TermEndDate": "2026-12-31",
        }
        result = transform_odata_deals([raw], version="v4")
        assert result[0]["startTerm"] == "2026-01-01"
        assert result[0]["endTerm"] == "2026-12-31"

    def test_default_version_is_v2(self) -> None:
        raw = {
            "CompanyCode": "1000",
            "TermStartDate": "/Date(1672531200000)/",
        }
        result = transform_odata_deals([raw])
        assert result[0]["startTerm"] == "2023-01-01"


class TestRateFieldMap:
    def test_includes_all_fixed_rate_fields(self) -> None:
        assert "ConditionPercentageRate" in RATE_FIELD_MAP
        assert RATE_FIELD_MAP["ConditionPercentageRate"] == "percentageRate"

    def test_includes_all_variable_rate_fields(self) -> None:
        assert (
            RATE_FIELD_MAP["InterestMarkupMarkdownValue"]
            == "interestMarkupMarkdownValue"
        )
        assert RATE_FIELD_MAP["InterestReference"] == "interestReference"

    def test_includes_new_estimated_rate_field(self) -> None:
        assert (
            RATE_FIELD_MAP["FinTransEstimatedInterestRate"] == "estimatedInterestRate"
        )

    def test_includes_new_category_fields(self) -> None:
        assert RATE_FIELD_MAP["FinConditionInterestCategory"] == "interestCategory"
        assert RATE_FIELD_MAP["FinCndnInterestCategoryName"] == "interestCategoryName"

    def test_has_six_entries(self) -> None:
        assert len(RATE_FIELD_MAP) == 6

    def test_transform_with_rate_map(self) -> None:
        raw = {
            "CompanyCode": "1000",
            "ConditionPercentageRate": "3.50",
            "InterestMarkupMarkdownValue": "",
            "InterestReference": "",
            "FinTransEstimatedInterestRate": "3.50",
            "FinConditionInterestCategory": "02",
            "FinCndnInterestCategoryName": "Fixed Rate",
            "TermStartDate": "/Date(1672531200000)/",
            "TermEndDate": "/Date(1703980800000)/",
            "AmountInTransactionCurrency": "1000000.00",
            "FinTransFlowNomAmtCrcy": "EUR",
        }
        result = transform_odata_deals([raw], rate_field_map=RATE_FIELD_MAP)
        deal = result[0]
        assert deal["percentageRate"] == "3.50"
        assert deal["interestMarkupMarkdownValue"] == ""
        assert deal["interestReference"] == ""
        assert deal["estimatedInterestRate"] == "3.50"
        assert deal["interestCategory"] == "02"
        assert deal["interestCategoryName"] == "Fixed Rate"
        assert deal["companyCode"] == "1000"
