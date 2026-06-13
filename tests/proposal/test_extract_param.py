from __future__ import annotations

import pytest


class TestExtractParamAmount:
    """Tests for _extract_param amount extraction from dispatch text."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("amount: 123000.00", "123000.00"),
            ("amount 123000.00", "123000.00"),
            ("increase amount: 123000.00", "123000.00"),
            ("increase_amount: 123000.00", "123000.00"),
            ("amount increase: 500000.00", "500000.00"),
            ("amount: 1,000,000.00", "1000000.00"),
            ("amount is 123000.00", "123000.00"),
            ("amount of 123000.00", "123000.00"),
            ("amount is 1,000,000.00", "1000000.00"),
            (
                "The required amount is 123000.00 EUR",
                "123000.00",
            ),
            ("amount is 500000", "500000.00"),
            ("amount: 50000", "50000.00"),
            ("amount is 50000", "50000.00"),
        ],
        ids=[
            "colon_decimal",
            "space_decimal",
            "increase_amount_colon",
            "increase_amount_underscore",
            "amount_increase_colon",
            "comma_separated",
            "filler_is",
            "filler_of",
            "filler_is_comma",
            "natural_language_sentence",
            "filler_is_integer",
            "colon_integer",
            "filler_is_integer_short",
        ],
    )
    def test_extracts_amount(self, text: str, expected: str) -> None:
        from app.proposal.agent import _extract_param

        result = _extract_param(text, "increase_amount", "amount")
        assert result == expected

    def test_returns_empty_when_no_amount(self) -> None:
        from app.proposal.agent import _extract_param

        assert _extract_param("no amount here", "amount") == ""

    def test_returns_empty_for_date_only_text(self) -> None:
        from app.proposal.agent import _extract_param

        assert _extract_param("the date is 2026-05-01", "amount") == ""


class TestExtractParamDate:
    """Tests for _extract_param date extraction."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("payment date of 2026-05-01", "2026-05-01"),
            ("date: 2026-04-16", "2026-04-16"),
            ("with a payment date of 2026-05-01.", "2026-05-01"),
        ],
        ids=["date_of", "date_colon", "natural_sentence"],
    )
    def test_extracts_date(self, text: str, expected: str) -> None:
        from app.proposal.agent import _extract_param

        result = _extract_param(text, "payment_date", "date")
        assert result == expected

    def test_returns_empty_when_no_date(self) -> None:
        from app.proposal.agent import _extract_param

        assert _extract_param("no date here", "date") == ""


class TestExtractParamCaseContextFallback:
    """Tests for CaseContext fallback when regex extraction misses."""

    def test_fallback_amount_from_case_context(self) -> None:
        from app.proposal.agent import _extract_param_with_fallback
        from app.common.types import CaseContext

        case_context = CaseContext(
            fields={"amount": "123000.00", "payment_date": "2026-05-01"}
        )
        amount, date = _extract_param_with_fallback(
            request="no parseable amount or date here",
            case_context=case_context,
        )
        assert amount == "123000.00"
        assert date == "2026-05-01"

    def test_regex_takes_precedence_over_case_context(self) -> None:
        from app.proposal.agent import _extract_param_with_fallback
        from app.common.types import CaseContext

        case_context = CaseContext(
            fields={"amount": "999.00", "payment_date": "2026-01-01"}
        )
        amount, date = _extract_param_with_fallback(
            request="The required amount is 123000.00 EUR with date 2026-05-01",
            case_context=case_context,
        )
        assert amount == "123000.00"
        assert date == "2026-05-01"

    def test_no_case_context_returns_empty(self) -> None:
        from app.proposal.agent import _extract_param_with_fallback

        amount, date = _extract_param_with_fallback(
            request="no parseable data",
            case_context=None,
        )
        assert amount == ""
        assert date == ""

    def test_partial_fallback_amount_only(self) -> None:
        from app.proposal.agent import _extract_param_with_fallback
        from app.common.types import CaseContext

        case_context = CaseContext(fields={"amount": "500000.00"})
        amount, date = _extract_param_with_fallback(
            request="date is 2026-05-01",
            case_context=case_context,
        )
        assert amount == "500000.00"
        assert date == "2026-05-01"
