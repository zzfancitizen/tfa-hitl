from __future__ import annotations

import re

ALPHANUMERIC_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AMOUNT_RE = re.compile(r"^\d+(\.\d{1,2})?$")


def escape_odata_string(value: str) -> str:
    return value.replace("'", "''")


def validate_odata_param(value: str, name: str, pattern: re.Pattern[str]) -> str:
    if not pattern.match(value):
        raise ValueError(f"Invalid {name}: {value!r}")
    return escape_odata_string(value)
