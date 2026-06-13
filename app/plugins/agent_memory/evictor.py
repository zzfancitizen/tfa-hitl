from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from app.plugins.agent_memory.client import AgentMemoryClient

logger = logging.getLogger(__name__)

_MAX_CONCURRENT_DELETES = 5

_ALREADY_GONE_CODES = frozenset({404, 410})


class _DeleteResult:
    __slots__ = ("evicted", "already_deleted", "failed")

    def __init__(
        self, *, evicted: int = 0, already_deleted: int = 0, failed: int = 0
    ) -> None:
        self.evicted = evicted
        self.already_deleted = already_deleted
        self.failed = failed


class AgentMemoryEvictor:
    def __init__(
        self,
        client: AgentMemoryClient,
        agent_id: str,
        ttl_seconds: float = 3600.0,
        cooldown_seconds: float = 300.0,
    ) -> None:
        self._client = client
        self._agent_id = agent_id
        self._ttl_seconds = ttl_seconds
        self._cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._last_run: float = 0.0

    def evict(self) -> int:
        now = time.monotonic()
        if (now - self._last_run) < self._cooldown_seconds:
            logger.debug("evictor.skipped_cooldown")
            return 0
        if not self._lock.acquire(blocking=False):
            logger.info("evictor.skipped_already_running")
            return 0
        try:
            self._last_run = now
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    return 0
                return loop.run_until_complete(self._do_evict())
            except RuntimeError:
                return asyncio.run(self._do_evict())
        finally:
            self._lock.release()

    async def _do_evict(self) -> int:
        start = time.monotonic()
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=self._ttl_seconds)
            result = await self._client.list_sessions(
                agent_id=self._agent_id,
                limit=100,
                order_by="updatedAt asc",
            )
            sessions = result.get("sessions", [])

            expired_ids: list[str] = []
            for session in sessions:
                updated_at = session.get("updatedAt")
                if updated_at:
                    session_time = datetime.fromisoformat(
                        updated_at.replace("Z", "+00:00")
                    )
                    if session_time < cutoff:
                        expired_ids.append(session["id"])

            if not expired_ids:
                return 0

            logger.info(
                "evictor.started",
                extra={
                    "expired_count": len(expired_ids),
                    "total_listed": len(sessions),
                },
            )

            semaphore = asyncio.Semaphore(_MAX_CONCURRENT_DELETES)

            async def _guarded_delete(session_id: str) -> str:
                async with semaphore:
                    try:
                        await self._client.delete_session(session_id)
                        logger.debug(
                            "evictor.session_deleted",
                            extra={"session_id": session_id},
                        )
                        return "evicted"
                    except httpx.HTTPStatusError as e:
                        if e.response.status_code in _ALREADY_GONE_CODES:
                            logger.debug(
                                "evictor.session_already_deleted",
                                extra={
                                    "session_id": session_id,
                                    "status_code": e.response.status_code,
                                },
                            )
                            return "already_deleted"
                        logger.warning(
                            "evictor.delete_failed",
                            extra={
                                "session_id": session_id,
                                "status_code": e.response.status_code,
                            },
                            exc_info=True,
                        )
                        return "failed"
                    except Exception:
                        logger.warning(
                            "evictor.delete_failed",
                            extra={"session_id": session_id},
                            exc_info=True,
                        )
                        return "failed"

            outcomes = await asyncio.gather(
                *[_guarded_delete(sid) for sid in expired_ids]
            )

            counts = _DeleteResult(
                evicted=sum(1 for o in outcomes if o == "evicted"),
                already_deleted=sum(1 for o in outcomes if o == "already_deleted"),
                failed=sum(1 for o in outcomes if o == "failed"),
            )

            elapsed_ms = (time.monotonic() - start) * 1000
            logger.info(
                "evictor.completed",
                extra={
                    "evicted": counts.evicted,
                    "already_deleted": counts.already_deleted,
                    "failed": counts.failed,
                    "elapsed_ms": f"{elapsed_ms:.1f}",
                },
            )
            return counts.evicted
        except Exception:
            logger.warning("evictor.failed", exc_info=True)
            return 0
