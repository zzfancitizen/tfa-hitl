from __future__ import annotations

import logging
import time
from typing import Protocol, runtime_checkable

import jwt

from app.providers.mcp.destination import (
    DestinationBinding,
    ResolvedMcpDestination,
    fetch_destination_config,
    fetch_destination_service_token,
)

logger = logging.getLogger(__name__)

_EXPIRY_BUFFER_SECONDS = 60


@runtime_checkable
class McpTokenProvider(Protocol):
    def get_server_url(self) -> str: ...
    def get_auth_headers(self) -> dict[str, str]: ...


def _is_token_expired(token: str) -> bool:
    try:
        jwt.decode(
            token,
            algorithms=["RS256"],
            options={"verify_exp": True, "verify_signature": False},
        )
    except jwt.ExpiredSignatureError:
        return True
    except jwt.PyJWTError:
        return True
    return False


def _is_token_near_expiry(token: str) -> bool:
    try:
        payload = jwt.decode(
            token,
            algorithms=["RS256"],
            options={"verify_exp": False, "verify_signature": False},
        )
        exp = payload.get("exp")
        if exp is None:
            return False
        return (exp - time.time()) < _EXPIRY_BUFFER_SECONDS
    except jwt.PyJWTError:
        return True


class DestinationTokenProvider:
    def __init__(
        self,
        *,
        binding: DestinationBinding,
        destination_name: str,
        server_id: str,
    ) -> None:
        self._binding = binding
        self._destination_name = destination_name
        self._server_id = server_id
        self._resolved: ResolvedMcpDestination | None = None

    def _resolve(self) -> ResolvedMcpDestination:
        dest_token = fetch_destination_service_token(self._binding)
        resolved = fetch_destination_config(
            self._destination_name, self._binding, dest_token
        )
        self._resolved = resolved
        logger.info(
            "mcp.auth.resolved",
            extra={
                "destination": self._destination_name,
                "server_id": self._server_id,
            },
        )
        return resolved

    def _ensure_resolved(self) -> ResolvedMcpDestination:
        if self._resolved is None:
            resolved = self._resolve()
        else:
            resolved = self._resolved
        if _is_token_expired(resolved.auth_token) or _is_token_near_expiry(
            resolved.auth_token
        ):
            logger.info("mcp.auth.token_refresh")
            resolved = self._resolve()
        return resolved

    def get_server_url(self) -> str:
        resolved = self._ensure_resolved()
        base = resolved.base_url.rstrip("/")
        return f"{base}/{self._server_id}"

    def get_auth_headers(self) -> dict[str, str]:
        resolved = self._ensure_resolved()
        return {"Authorization": f"Bearer {resolved.auth_token}"}
