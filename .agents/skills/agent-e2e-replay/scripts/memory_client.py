"""Tiny self-contained Agent Memory reader.

Per D8: does NOT import app.plugins.agent_memory.client. Implements
ONLY the two operations the runner needs:
  - OAuth token fetch
  - get_chat_history(session_id) via OData $orderby=createdAt asc

Discovers the session_id the pod wrote to by replicating the pod's
metadata `_context_id` filter (no shared code, just shared protocol).
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_SESSION_BASE_PATH = "/odata/v4/session/Sessions"


class MemoryReader:
    """Minimal read-only client for Agent Memory chat history."""

    def __init__(
        self,
        base_url: str,
        token_url: str,
        client_id: str,
        client_secret: str,
        timeout: float = 15.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._timeout = timeout
        self._token: str | None = None

    async def _fetch_token(self, client: httpx.AsyncClient) -> str:
        if self._token:
            return self._token
        resp = await client.post(
            self._token_url,
            auth=(self._client_id, self._client_secret),
            data={"grant_type": "client_credentials"},
        )
        resp.raise_for_status()
        self._token = resp.json()["access_token"]
        return self._token

    async def _get(self, client: httpx.AsyncClient, path: str) -> dict[str, Any]:
        token = await self._fetch_token(client)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        url = f"{self._base_url}{path}"
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    async def find_session_id(
        self, context_id: str, agent_id: str
    ) -> str | None:
        """Find session_id by metadata _context_id filter (cross-pod safe)."""
        safe_agent = agent_id.replace("'", "''")
        search_key = f'"_context_id":"{context_id}"'
        safe_search = search_key.replace("'", "''")
        path = (
            f"{_SESSION_BASE_PATH}"
            f"?$filter=agentId eq '{safe_agent}'"
            f" and contains(metadata,'{safe_search}')"
            f"&$top=1&$orderby=updatedAt desc"
        )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            data = await self._get(client, path)
        sessions = data.get("value", [])
        if not sessions:
            return None
        return sessions[0]["id"]

    async def get_chat_history(
        self, session_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Return chat messages ordered by createdAt asc."""
        path = (
            f"{_SESSION_BASE_PATH}({session_id})/chatHistory"
            f"?$top={limit}&$skip=0&$orderby=createdAt asc"
        )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            data = await self._get(client, path)
        return list(data.get("value", []))
