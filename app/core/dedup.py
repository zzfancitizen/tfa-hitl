from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)


_ANON_TENANT_SENTINEL = "_anon"


class RequestDeduplicator:
    """Deduplicates in-flight requests by JSON-RPC id, scoped per tenant.

    When a duplicate (tenant, id) arrives while the original is still
    processing, the duplicate waits for the original to finish and returns
    its cached response instead of running the pipeline again.

    The cache key is ``(tenant_id, jsonrpc_id)`` so that two tenants posting
    ``message/send`` with the same ``id`` (e.g., ``id=1`` — the JSON-RPC
    default) receive their own responses, not each other's. Requests with
    no resolvable tenant (missing or unparseable Authorization header) share
    one anonymous bucket; they cannot leak to or from authenticated tenants.
    See review S1 for context.
    """

    def __init__(
        self,
        *,
        result_ttl: float = 300.0,
        wait_timeout: float = 120.0,
    ) -> None:
        self._inflight: dict[tuple[str, str], asyncio.Event] = {}
        self._results: dict[
            tuple[str, str], tuple[list[dict[str, object]] | None, float]
        ] = {}
        self._result_ttl = result_ttl
        self._wait_timeout = wait_timeout

    @staticmethod
    def _key(jsonrpc_id: str, tenant_id: str | None) -> tuple[str, str]:
        return (tenant_id or _ANON_TENANT_SENTINEL, jsonrpc_id)

    async def check(
        self,
        jsonrpc_id: str,
        *,
        tenant_id: str | None,
    ) -> list[dict[str, object]] | None:
        """Check if a request with this (tenant, id) is in-flight or cached.

        Returns cached response messages if duplicate, None if new request.
        """
        self._evict_expired()
        key = self._key(jsonrpc_id, tenant_id)

        cached = self._results.get(key)
        if cached is not None:
            messages, ts = cached
            if time.monotonic() - ts < self._result_ttl and messages is not None:
                logger.info(
                    "dedup.cache_hit",
                    extra={"jsonrpc_id": jsonrpc_id, "tenant_id": tenant_id},
                )
                return messages
            self._results.pop(key, None)
            return None

        event = self._inflight.get(key)
        if event is not None:
            logger.info(
                "dedup.waiting",
                extra={"jsonrpc_id": jsonrpc_id, "tenant_id": tenant_id},
            )
            try:
                await asyncio.wait_for(event.wait(), timeout=self._wait_timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "dedup.wait_timeout",
                    extra={"jsonrpc_id": jsonrpc_id, "tenant_id": tenant_id},
                )
                return None

            cached = self._results.get(key)
            if cached is not None:
                messages, _ = cached
                return messages
            return None

        return None

    def register(self, jsonrpc_id: str, *, tenant_id: str | None) -> None:
        """Mark a (tenant, id) request as in-flight."""
        key = self._key(jsonrpc_id, tenant_id)
        self._inflight[key] = asyncio.Event()
        logger.info(
            "dedup.registered",
            extra={"jsonrpc_id": jsonrpc_id, "tenant_id": tenant_id},
        )

    def complete(
        self,
        jsonrpc_id: str,
        messages: list[dict[str, object]] | None,
        *,
        tenant_id: str | None,
    ) -> None:
        """Store response and signal waiters for this (tenant, id)."""
        key = self._key(jsonrpc_id, tenant_id)
        event = self._inflight.pop(key, None)
        if messages is not None:
            self._results[key] = (messages, time.monotonic())
        if event is not None:
            event.set()
        logger.info(
            "dedup.completed",
            extra={
                "jsonrpc_id": jsonrpc_id,
                "tenant_id": tenant_id,
                "has_response": messages is not None,
            },
        )

    def _evict_expired(self) -> None:
        now = time.monotonic()
        expired = [
            k for k, (_, ts) in self._results.items() if now - ts >= self._result_ttl
        ]
        for k in expired:
            self._results.pop(k, None)
