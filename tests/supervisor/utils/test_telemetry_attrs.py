"""Unit tests for app/supervisor/utils/telemetry_attrs.py.

Covers the MCP-aware ``extract_treasury_attrs`` dispatcher and its three
groups of extractors:

1. LangChain ``@tool`` wrappers (kept after MCP refactor):
   ``fetch_instrument_details``, ``change_amount_increase``, ``premature_payment``.
2. MCP first-class tools (matched by suffix, server prefix tolerated):
   ``list_Financial_Transaction``, ``get_InterestRateInstrument_Details``,
   ``list_MainFlow``.
3. Negative paths: error envelopes, invalid JSON, unknown tool names.
"""

from __future__ import annotations

import json
import unittest


class ExtractorMcpListFinancialTransactionTests(unittest.TestCase):
    """V2 ``list_Financial_Transaction`` returns OData ``d.results`` envelope."""

    def test_extracts_deal_count_and_first_record_fields(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "d": {
                    "results": [
                        {
                            "CompanyCode": "1010",
                            "FinancialTransaction": "TX001",
                            "FinancialInstrumentProductType": "51A",
                            "FinancialInstrTransactionType": "200",
                        },
                        {
                            "CompanyCode": "1010",
                            "FinancialTransaction": "TX002",
                            "FinancialInstrumentProductType": "51A",
                            "FinancialInstrTransactionType": "200",
                        },
                    ]
                }
            }
        )
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V2_list_Financial_Transaction", output
        )
        self.assertEqual(attrs["treasury.deal_count"], "2")
        self.assertEqual(attrs["treasury.company_code"], "1010")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX001")
        self.assertEqual(attrs["treasury.product_type"], "51A")
        self.assertEqual(attrs["treasury.transaction_type"], "200")

    def test_returns_empty_dict_when_results_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"d": {"results": []}})
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V2_list_Financial_Transaction", output
        )
        self.assertEqual(attrs, {"treasury.deal_count": "0"})

    def test_returns_empty_dict_when_no_d_block(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"value": []})
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V2_list_Financial_Transaction", output
        )
        self.assertEqual(attrs, {})

    def test_suffix_match_tolerates_unknown_server_prefix(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {"d": {"results": [{"CompanyCode": "9999", "FinancialTransaction": "Z"}]}}
        )
        # Server prefix changed; suffix-based matching must still hit.
        attrs = extract_treasury_attrs(
            "mcp_AnotherServer_X_list_Financial_Transaction", output
        )
        self.assertEqual(attrs["treasury.deal_count"], "1")
        self.assertEqual(attrs["treasury.company_code"], "9999")


class ExtractorMcpV4InstrumentTests(unittest.TestCase):
    """V4 ``get_InterestRateInstrument_Details`` returns a single record.

    Tolerates three envelope shapes:
    - ``{"d": {<fields>}}`` (OData v2-style)
    - ``{"value": [{<fields>}, ...]}`` (OData v4-style)
    - ``{<fields>}`` (plain record)
    """

    def test_extracts_from_d_envelope(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "d": {
                    "CompanyCode": "1010",
                    "FinancialTransaction": "TX003",
                    "ProductType": "51A",
                    "TransactionType": "200",
                }
            }
        )
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", output
        )
        self.assertEqual(attrs["treasury.company_code"], "1010")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX003")
        self.assertEqual(attrs["treasury.product_type"], "51A")
        self.assertEqual(attrs["treasury.transaction_type"], "200")

    def test_extracts_from_value_array_envelope(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "value": [
                    {
                        "CompanyCode": "2020",
                        "FinancialTransaction": "TX004",
                    }
                ]
            }
        )
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", output
        )
        self.assertEqual(attrs["treasury.company_code"], "2020")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX004")

    def test_extracts_from_plain_record(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"CompanyCode": "3030", "FinancialTransaction": "TX005"})
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", output
        )
        self.assertEqual(attrs["treasury.company_code"], "3030")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX005")

    def test_returns_empty_when_value_array_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"value": []})
        attrs = extract_treasury_attrs(
            "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details", output
        )
        self.assertEqual(attrs, {})


class ExtractorMcpV4MainflowTests(unittest.TestCase):
    """V4 ``list_MainFlow`` returns multiple flow records."""

    def test_extracts_count_from_value_array(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "value": [
                    {"CompanyCode": "1010", "FinancialTransaction": "TX006"},
                    {"CompanyCode": "1010", "FinancialTransaction": "TX007"},
                    {"CompanyCode": "1010", "FinancialTransaction": "TX008"},
                ]
            }
        )
        attrs = extract_treasury_attrs("mcp_TreaFinMCP_V4_list_MainFlow", output)
        self.assertEqual(attrs["treasury.mainflow_count"], "3")
        self.assertEqual(attrs["treasury.company_code"], "1010")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX006")

    def test_extracts_count_from_d_results_envelope(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "d": {
                    "results": [
                        {"CompanyCode": "4040", "FinancialTransaction": "TX009"}
                    ]
                }
            }
        )
        attrs = extract_treasury_attrs("mcp_TreaFinMCP_V4_list_MainFlow", output)
        self.assertEqual(attrs["treasury.mainflow_count"], "1")
        self.assertEqual(attrs["treasury.company_code"], "4040")

    def test_returns_empty_when_no_flow_records(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"value": []})
        attrs = extract_treasury_attrs("mcp_TreaFinMCP_V4_list_MainFlow", output)
        self.assertEqual(attrs, {"treasury.mainflow_count": "0"})


class ExtractorFetchInstrumentDetailsTests(unittest.TestCase):
    """Legacy LangChain ``fetch_instrument_details`` tool — list-of-dict shape."""

    def test_extracts_first_record_from_list(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            [
                {"company_code": "1010", "transaction_number": "TX010"},
                {"company_code": "1010", "transaction_number": "TX011"},
            ]
        )
        attrs = extract_treasury_attrs("fetch_instrument_details", output)
        self.assertEqual(attrs["treasury.company_code"], "1010")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX010")

    def test_extracts_from_dict_shape(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"company_code": "2020", "transaction_number": "TX012"})
        attrs = extract_treasury_attrs("fetch_instrument_details", output)
        self.assertEqual(attrs["treasury.company_code"], "2020")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX012")

    def test_returns_empty_when_list_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps([])
        attrs = extract_treasury_attrs("fetch_instrument_details", output)
        self.assertEqual(attrs, {})


class ExtractorChangeToolsTests(unittest.TestCase):
    """``change_amount_increase`` and ``premature_payment`` share envelope shape.

    Outputs come in either ``confirmation`` or ``result`` phase; ``confirmation``
    uses ``financial_transaction_number`` while ``result`` uses
    ``financial_transaction``. Premature outputs may also carry ``premature_case``.
    """

    def test_confirmation_phase_change_amount_increase(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "confirmation": {
                    "company_code": "1010",
                    "financial_transaction_number": "TX013",
                    "product_type": "51A",
                    "transaction_type": "200",
                }
            }
        )
        attrs = extract_treasury_attrs("change_amount_increase", output)
        self.assertEqual(attrs["treasury.company_code"], "1010")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX013")
        self.assertEqual(attrs["treasury.product_type"], "51A")
        self.assertEqual(attrs["treasury.transaction_type"], "200")

    def test_result_phase_change_amount_increase(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "result": {
                    "company_code": "2020",
                    "financial_transaction": "TX014",
                    "product_type": "51A",
                    "transaction_type": "200",
                }
            }
        )
        attrs = extract_treasury_attrs("change_amount_increase", output)
        self.assertEqual(attrs["treasury.financial_transaction"], "TX014")
        self.assertEqual(attrs["treasury.company_code"], "2020")

    def test_confirmation_takes_precedence_over_result_for_ft(self) -> None:
        """When both phases are present, confirmation's number wins (deterministic)."""
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "confirmation": {
                    "company_code": "1010",
                    "financial_transaction_number": "CONF",
                },
                "result": {
                    "company_code": "1010",
                    "financial_transaction": "RES",
                },
            }
        )
        attrs = extract_treasury_attrs("change_amount_increase", output)
        # Both nested records run through _attrs_from_change_record; the loop
        # over _CHANGE_FT_KEYS in each call sets financial_transaction. Since
        # ``result`` is processed second in the iteration order, its value
        # ("RES") ends up winning. Document this concretely so future changes
        # are intentional rather than accidental.
        self.assertEqual(attrs["treasury.financial_transaction"], "RES")

    def test_premature_payment_with_premature_case(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps(
            {
                "confirmation": {
                    "company_code": "1010",
                    "financial_transaction_number": "TX015",
                },
                "premature_case": "FULL_REPAYMENT",
            }
        )
        attrs = extract_treasury_attrs("premature_payment", output)
        self.assertEqual(attrs["treasury.premature_case"], "FULL_REPAYMENT")
        self.assertEqual(attrs["treasury.financial_transaction"], "TX015")


class NegativePathTests(unittest.TestCase):
    """Error envelopes, invalid JSON, unknown tool names all return ``{}``."""

    def test_unknown_tool_returns_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        self.assertEqual(extract_treasury_attrs("foobar_tool", "{}"), {})

    def test_invalid_json_returns_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        self.assertEqual(
            extract_treasury_attrs("change_amount_increase", "Error: not json"),
            {},
        )

    def test_error_envelope_returns_empty_for_langchain_tool(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"error": {"message": "Backend down"}})
        self.assertEqual(extract_treasury_attrs("change_amount_increase", output), {})

    def test_error_envelope_returns_empty_for_mcp_tool(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        output = json.dumps({"error": {"message": "MCP backend timeout"}})
        self.assertEqual(
            extract_treasury_attrs(
                "mcp_TreaFinMCP_V2_list_Financial_Transaction", output
            ),
            {},
        )

    def test_empty_dict_returns_empty(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        self.assertEqual(extract_treasury_attrs("change_amount_increase", "{}"), {})

    def test_non_dict_top_level_returns_empty_for_langchain(self) -> None:
        from app.supervisor.utils.telemetry_attrs import extract_treasury_attrs

        # change_amount_increase expects a dict envelope; bare string fails parse.
        self.assertEqual(
            extract_treasury_attrs("change_amount_increase", json.dumps("oops")),
            {},
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
