from __future__ import annotations

import json
from unittest.mock import MagicMock

from app.providers.odata.http_helpers import (
    DEFAULT_DESTINATION_NAME,
    REQUEST_TIMEOUT,
    SENSITIVE_HEADERS,
    extract_odata_error,
    redact_headers,
)


class TestRedactHeaders:
    def test_redacts_authorization(self) -> None:
        result = redact_headers({"Authorization": "Bearer token123"})
        assert result["Authorization"] == "***"

    def test_redacts_cookie(self) -> None:
        result = redact_headers({"Cookie": "session=abc"})
        assert result["Cookie"] == "***"

    def test_redacts_csrf_token(self) -> None:
        result = redact_headers({"x-csrf-token": "tok123"})
        assert result["x-csrf-token"] == "***"

    def test_redacts_set_cookie(self) -> None:
        result = redact_headers({"Set-Cookie": "sid=xyz"})
        assert result["Set-Cookie"] == "***"

    def test_preserves_non_sensitive_headers(self) -> None:
        result = redact_headers(
            {"Accept": "application/json", "Content-Type": "text/xml"}
        )
        assert result["Accept"] == "application/json"
        assert result["Content-Type"] == "text/xml"

    def test_case_insensitive_redaction(self) -> None:
        result = redact_headers({"AUTHORIZATION": "Bearer X"})
        assert result["AUTHORIZATION"] == "***"

    def test_empty_dict(self) -> None:
        assert redact_headers({}) == {}


class TestExtractOdataError:
    def test_extracts_error_message_from_odata_json(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {"message": {"value": "Entity not found"}}
        }
        assert extract_odata_error(response) == "Entity not found"

    def test_falls_back_to_text_on_invalid_json(self) -> None:
        response = MagicMock()
        response.json.side_effect = json.JSONDecodeError("msg", "doc", 0)
        response.text = "Internal Server Error"
        assert extract_odata_error(response) == "Internal Server Error"

    def test_falls_back_to_text_on_missing_error_key(self) -> None:
        response = MagicMock()
        response.json.return_value = {"status": "fail"}
        response.text = "Bad Response"
        assert extract_odata_error(response) == "Bad Response"

    def test_truncates_long_text_fallback(self) -> None:
        response = MagicMock()
        response.json.side_effect = TypeError()
        response.text = "X" * 1000
        result = extract_odata_error(response)
        assert len(result) == 200


class TestConstants:
    def test_sensitive_headers_is_frozenset(self) -> None:
        assert isinstance(SENSITIVE_HEADERS, frozenset)

    def test_request_timeout_is_positive(self) -> None:
        assert REQUEST_TIMEOUT > 0

    def test_default_destination_name_is_string(self) -> None:
        assert isinstance(DEFAULT_DESTINATION_NAME, str)
        assert len(DEFAULT_DESTINATION_NAME) > 0


class TestExtractOdataErrorDetails:
    def test_appends_single_detail_message(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "Primary"},
                "details": [{"message": "Field X required"}],
            }
        }
        assert extract_odata_error(response) == "Primary; Field X required"

    def test_appends_multiple_detail_messages_in_order(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "Primary"},
                "details": [
                    {"message": "Field A invalid"},
                    {"message": "Field B missing"},
                ],
            }
        }
        assert (
            extract_odata_error(response) == "Primary; Field A invalid; Field B missing"
        )

    def test_skips_empty_detail_messages(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "Primary"},
                "details": [{"message": ""}, {"message": "Valid error"}],
            }
        }
        assert extract_odata_error(response) == "Primary; Valid error"

    def test_ignores_non_list_details(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "Primary"},
                "details": "unexpected",
            }
        }
        assert extract_odata_error(response) == "Primary"

    def test_no_details_key_returns_primary_only(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {"message": {"value": "Entity not found"}}
        }
        assert extract_odata_error(response) == "Entity not found"

    def test_skips_non_dict_detail_items(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "P"},
                "details": ["bad", {"message": "good"}],
            }
        }
        assert extract_odata_error(response) == "P; good"

    def test_does_not_append_details_when_primary_falls_back_to_text(self) -> None:
        response = MagicMock()
        response.json.return_value = {"error": {"details": [{"message": "leak"}]}}
        response.text = "Bad Response"
        assert extract_odata_error(response) == "Bad Response"

    def test_redaction_triggered_by_detail(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": {"value": "Polite primary"},
                "details": [{"message": "ABAP exception in /usr/sap/foo"}],
            }
        }
        response.status_code = 500
        assert extract_odata_error(response) == "SAP backend error (HTTP 500)"

    def test_does_not_crash_when_error_value_is_not_dict(self) -> None:
        response = MagicMock()
        response.json.return_value = {"error": "unexpected_string"}
        response.text = "fallback"
        assert extract_odata_error(response) == "fallback"

    def test_falls_back_to_text_when_message_is_unexpected_type(self) -> None:
        response = MagicMock()
        response.json.return_value = {"error": {"message": 42}}
        response.text = "fallback"
        assert extract_odata_error(response) == "fallback"


class TestExtractOdataErrorV4:
    def test_v4_plain_string_message_extracted(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {"code": "400", "message": "Authorization failed"}
        }
        response.status_code = 400
        assert extract_odata_error(response) == "Authorization failed"

    def test_v2_nested_still_works(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {"message": {"value": "Entity not found"}}
        }
        assert extract_odata_error(response) == "Entity not found"

    def test_v4_with_details(self) -> None:
        response = MagicMock()
        response.json.return_value = {
            "error": {
                "message": "Primary error",
                "details": [{"message": "Field X required"}],
            }
        }
        assert extract_odata_error(response) == "Primary error; Field X required"

    def test_v4_redaction(self) -> None:
        response = MagicMock()
        response.json.return_value = {"error": {"message": "ABAP exception occurred"}}
        response.status_code = 400
        assert extract_odata_error(response) == "SAP backend error (HTTP 400)"
