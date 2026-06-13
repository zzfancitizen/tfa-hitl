from __future__ import annotations

import pytest

from app.providers.llm.router import _extract_provider


@pytest.mark.parametrize(
    "model,expected",
    [
        ("anthropic--claude-sonnet-4", "anthropic"),
        ("sap/anthropic--claude-4.6-opus", "anthropic"),
        ("claude-3-5-sonnet", "anthropic"),
        ("gpt-4o", "openai"),
        ("openai--gpt-4o-mini", "openai"),
        ("o1-preview", "openai"),
        ("o3-mini", "openai"),
        ("gemini-1.5-pro", "google"),
        ("google--gemini-2.0-flash", "google"),
        ("unknown-model-xyz", "sap-aicore"),
        ("", "sap-aicore"),
    ],
)
def test_extract_provider_from_model(model: str, expected: str) -> None:
    assert _extract_provider(model) == expected
