from __future__ import annotations

import json

import httpx

SENSITIVE_HEADERS = frozenset({"authorization", "cookie", "x-csrf-token", "set-cookie"})
REQUEST_TIMEOUT = 45.0
DEFAULT_DESTINATION_NAME = "ER1_001"


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        k: ("***" if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers.items()
    }


_SENSITIVE_PATTERNS: frozenset[str] = frozenset(
    {
        "/usr/sap/",
        "ABAP",
        "CX_",
        "RAISE_EXCEPTION",
        "Traceback",
    }
)


def extract_odata_error(response: httpx.Response) -> str:
    body: dict[str, object] = {}
    try:
        body = response.json()
        msg = body["error"]["message"]
        if isinstance(msg, dict):
            raw = str(msg["value"])
        elif isinstance(msg, str):
            raw = msg
        else:
            raise KeyError("message")
    except (json.JSONDecodeError, KeyError, TypeError):
        body = {}
        raw = response.text[:200]

    error_obj = body.get("error")
    details = error_obj.get("details", []) if isinstance(error_obj, dict) else []
    if isinstance(details, list):
        detail_msgs = [
            str(item.get("message", ""))
            for item in details
            if isinstance(item, dict) and str(item.get("message", "")).strip()
        ]
        if detail_msgs:
            raw = "; ".join([raw] + detail_msgs)

    lower = raw.lower()
    if any(p.lower() in lower for p in _SENSITIVE_PATTERNS):
        return f"SAP backend error (HTTP {response.status_code})"
    return raw
