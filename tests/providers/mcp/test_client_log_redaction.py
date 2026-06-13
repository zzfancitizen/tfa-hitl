"""Phase B — H9 regression.

Before this phase, ``McpClient.call_tool`` emitted a ``logger.debug``
record with ``raw_content=text[:2000]``. The MCP V4 endpoints we call
return treasury data — deal amounts, currency codes, counterparty
names. DEBUG logs are off in prod by default but PII / commercially
sensitive data leaking into observability backends if DEBUG is ever
toggled is a compliance red line.

The fix is a structural summary: parse the JSON envelope, emit shape
+ field names + record count. Never the values.
"""

from __future__ import annotations

import json

from app.providers.mcp.client import _summarize_response_for_log


class TestSummarizeResponseForLog:
    def test_value_list_emits_count_and_first_record_keys(self) -> None:
        body = json.dumps(
            {
                "value": [
                    {
                        "FinancialTransaction": "1000000011",
                        "PaymentAmount": "500000.00",
                        "CounterpartyName": "Bank XYZ",
                    },
                    {
                        "FinancialTransaction": "1000000012",
                        "PaymentAmount": "100000.00",
                        "CounterpartyName": "Bank ABC",
                    },
                ]
            }
        )

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "list"
        assert summary["count"] == 2
        assert "FinancialTransaction" in summary["first_record_keys"]
        # No values must leak.
        assert "Bank XYZ" not in json.dumps(summary)
        assert "500000.00" not in json.dumps(summary)

    def test_value_object_emits_keys(self) -> None:
        body = json.dumps(
            {
                "value": {
                    "FinancialTransaction": "1000000011",
                    "PaymentAmount": "500000.00",
                }
            }
        )

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "object"
        assert "FinancialTransaction" in summary["keys"]
        assert "500000.00" not in json.dumps(summary)

    def test_top_level_object_without_value_envelope(self) -> None:
        body = json.dumps({"FieldA": "secret", "FieldB": "secret2"})

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "object"
        assert "FieldA" in summary["keys"]
        assert "FieldB" in summary["keys"]
        assert "secret" not in json.dumps(summary)

    def test_empty_value_list(self) -> None:
        body = json.dumps({"value": []})

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "list"
        assert summary["count"] == 0
        assert summary["first_record_keys"] == []

    def test_non_json_falls_back_to_text_length(self) -> None:
        body = "not valid json — but contains secret=ABC123"

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "text"
        assert summary["length"] == len(body)
        assert "secret" not in json.dumps(summary)
        assert "ABC123" not in json.dumps(summary)

    def test_value_list_of_non_dict_records(self) -> None:
        body = json.dumps({"value": ["a", "b", "c"]})

        summary = _summarize_response_for_log(body)

        assert summary["shape"] == "list"
        assert summary["count"] == 3
        # Non-dict records: no keys to emit, but must not include values.
        assert summary["first_record_keys"] == []
