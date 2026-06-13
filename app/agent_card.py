from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse


def _derive_base_url(request: Request) -> str:
    env_url = os.getenv("AGENT_PUBLIC_URL", "").strip().rstrip("/")
    if env_url:
        return env_url
    scheme = request.url.scheme
    host = request.headers.get("host", "")
    return f"{scheme}://{host}".rstrip("/")


def load_and_enrich_agent_card(request: Request) -> JSONResponse:
    file_path = Path(__file__).resolve().parent.parent / ".well-known" / "agent.json"
    with file_path.open("r", encoding="utf-8") as f:
        card: dict[str, Any] = json.load(f)

    base_url = _derive_base_url(request)

    supported_interfaces = card.get("supportedInterfaces", [])
    for interface in supported_interfaces:
        if isinstance(interface, dict):
            current_url = interface.get("url", "")
            if not current_url or "{{" in current_url:
                interface["url"] = base_url

    card["supportedInterfaces"] = supported_interfaces
    return JSONResponse(card)
