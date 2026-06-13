from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

is_external_request: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "is_external_request", default=False
)


@dataclass(frozen=True)
class ObserverEvent:
    event_type: str
    context_id: str
    text: str
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    task_id: str | None = None
    sender: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self))


_SENDER_PREFIXES: dict[str, str] = {
    "orch": "Orchestrator",
    "orchestrator": "Orchestrator",
}


def extract_sender_from_context_id(context_id: str | None) -> str | None:
    if not context_id:
        return None
    lower = context_id.lower()
    for prefix, label in _SENDER_PREFIXES.items():
        if lower.startswith(prefix):
            return label
    return None


class ObserverBus:
    def __init__(self, *, max_queue_size: int = 100) -> None:
        self._subscribers: dict[str, asyncio.Queue[ObserverEvent | None]] = {}
        self._lock = asyncio.Lock()
        self._max_queue_size = max_queue_size

    @property
    def has_subscribers(self) -> bool:
        return len(self._subscribers) > 0

    async def publish(self, event: ObserverEvent) -> None:
        if not self._subscribers:
            return
        async with self._lock:
            for sub_id, queue in self._subscribers.items():
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    logger.warning(
                        "observer.queue_full",
                        extra={"subscriber_id": sub_id},
                    )

    async def subscribe(self) -> tuple[str, AsyncIterator[ObserverEvent]]:
        sub_id = str(uuid.uuid4())
        queue: asyncio.Queue[ObserverEvent | None] = asyncio.Queue(
            maxsize=self._max_queue_size
        )
        async with self._lock:
            self._subscribers[sub_id] = queue

        async def _iterate() -> AsyncIterator[ObserverEvent]:
            try:
                while True:
                    event = await queue.get()
                    if event is None:
                        break
                    yield event
            except asyncio.CancelledError:
                return

        return sub_id, _iterate()

    async def unsubscribe(self, sub_id: str) -> None:
        async with self._lock:
            queue = self._subscribers.pop(sub_id, None)
        if queue is not None:
            await queue.put(None)


observer_bus = ObserverBus()
