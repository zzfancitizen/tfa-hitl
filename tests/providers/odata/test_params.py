from __future__ import annotations

import re

import pytest


class TestEscapeOdataString:
    def test_escapes_single_quote(self) -> None:
        from app.providers.odata.params import escape_odata_string

        assert escape_odata_string("it's") == "it''s"

    def test_no_quotes_unchanged(self) -> None:
        from app.providers.odata.params import escape_odata_string

        assert escape_odata_string("hello") == "hello"

    def test_multiple_quotes(self) -> None:
        from app.providers.odata.params import escape_odata_string

        assert escape_odata_string("a'b'c") == "a''b''c"

    def test_empty_string(self) -> None:
        from app.providers.odata.params import escape_odata_string

        assert escape_odata_string("") == ""


class TestValidateOdataParam:
    def test_valid_alphanumeric_returns_escaped(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE, validate_odata_param

        result = validate_odata_param("ABC123", "test", ALPHANUMERIC_RE)
        assert result == "ABC123"

    def test_invalid_alphanumeric_raises(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE, validate_odata_param

        with pytest.raises(ValueError, match="Invalid test"):
            validate_odata_param("invalid!@#", "test", ALPHANUMERIC_RE)

    def test_valid_date_returns_escaped(self) -> None:
        from app.providers.odata.params import DATE_RE, validate_odata_param

        result = validate_odata_param("2024-01-15", "date", DATE_RE)
        assert result == "2024-01-15"

    def test_invalid_date_raises(self) -> None:
        from app.providers.odata.params import DATE_RE, validate_odata_param

        with pytest.raises(ValueError, match="Invalid date"):
            validate_odata_param("not-a-date", "date", DATE_RE)

    def test_escapes_matching_value(self) -> None:
        from app.providers.odata.params import validate_odata_param

        pattern = re.compile(r"^.*$")
        result = validate_odata_param("it's", "test", pattern)
        assert result == "it''s"


class TestRegexPatterns:
    def test_alphanumeric_matches_letters_digits_underscore_dash(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE

        assert ALPHANUMERIC_RE.match("ABC_123-def")

    def test_alphanumeric_rejects_special_chars(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE

        assert not ALPHANUMERIC_RE.match("bad!value")

    def test_alphanumeric_rejects_over_40_chars(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE

        assert not ALPHANUMERIC_RE.match("A" * 41)

    def test_alphanumeric_rejects_empty(self) -> None:
        from app.providers.odata.params import ALPHANUMERIC_RE

        assert not ALPHANUMERIC_RE.match("")

    def test_date_matches_valid_date(self) -> None:
        from app.providers.odata.params import DATE_RE

        assert DATE_RE.match("2024-01-15")

    def test_date_rejects_invalid_format(self) -> None:
        from app.providers.odata.params import DATE_RE

        assert not DATE_RE.match("01-15-2024")

    def test_amount_matches_decimal(self) -> None:
        from app.providers.odata.params import AMOUNT_RE

        assert AMOUNT_RE.match("1234.56")

    def test_amount_matches_integer(self) -> None:
        from app.providers.odata.params import AMOUNT_RE

        assert AMOUNT_RE.match("100")

    def test_amount_rejects_negative(self) -> None:
        from app.providers.odata.params import AMOUNT_RE

        assert not AMOUNT_RE.match("-100.00")
