from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, AsyncIterator, Iterator, Optional, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    RunnableConfig,
)

from app.plugins.agent_memory.message_converter import (
    langchain_to_odata,
    merge_chunked_odata,
    odata_to_langchain,
)

if TYPE_CHECKING:
    from app.plugins.agent_memory.client import AgentMemoryClient

logger = logging.getLogger(__name__)

_DEFAULT_TTL_SECONDS: float = 3600.0
_DEFAULT_MAX_HISTORY_MESSAGES: int = 50
_DEFAULT_HISTORY_MAX_TOKENS: int = 100_000
_APPROX_CHARS_PER_TOKEN: int = 4


def _resolve_ttl(explicit: float | None) -> float:
    if explicit is not None:
        return explicit
    env_value = os.environ.get("SESSION_TTL_SECONDS")
    if env_value:
        try:
            return float(env_value)
        except ValueError:
            pass
    return _DEFAULT_TTL_SECONDS


def _resolve_max_history(explicit: int | None) -> int:
    if explicit is not None:
        return explicit
    env_value = os.environ.get("MAX_HISTORY_MESSAGES")
    if env_value:
        try:
            return int(env_value)
        except ValueError:
            pass
    return _DEFAULT_MAX_HISTORY_MESSAGES


def _resolve_history_max_tokens(explicit: int | None) -> int:
    if explicit is not None:
        return explicit
    env_value = os.environ.get("HISTORY_MAX_TOKENS")
    if env_value:
        try:
            return int(env_value)
        except ValueError:
            pass
    return _DEFAULT_HISTORY_MAX_TOKENS


def _is_user_visible(msg: BaseMessage) -> bool:
    if isinstance(msg, HumanMessage):
        return True
    if isinstance(msg, AIMessage) and not msg.tool_calls:
        return True
    return False


def _is_session_expired(session_info: dict[str, Any], ttl_seconds: float) -> bool:
    updated_at = session_info.get("updatedAt")
    if not updated_at:
        return False
    try:
        session_time = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
        cutoff = datetime.now(timezone.utc).timestamp() - ttl_seconds
        return session_time.timestamp() < cutoff
    except (ValueError, TypeError):
        return False


def _approximate_tokens(messages: list[BaseMessage]) -> int:
    total_chars = sum(
        len(m.content) if isinstance(m.content, str) else 0 for m in messages
    )
    return total_chars // _APPROX_CHARS_PER_TOKEN


def _trim_to_token_budget(
    messages: list[BaseMessage], max_tokens: int
) -> list[BaseMessage]:
    if _approximate_tokens(messages) <= max_tokens:
        return messages
    result: list[BaseMessage] = []
    running = 0
    for msg in reversed(messages):
        chars = len(msg.content) if isinstance(msg.content, str) else 0
        tokens = chars // _APPROX_CHARS_PER_TOKEN
        if running + tokens > max_tokens:
            break
        result.append(msg)
        running += tokens
    result.reverse()
    return result


class HybridCheckpointer(BaseCheckpointSaver):
    """In-memory checkpointer with Agent Memory cross-turn persistence.

    Intra-turn: delegates to MemorySaver (fast, no external calls).
    Cross-turn: loads history from Agent Memory at turn start, persists
    only user-visible messages (HumanMessage + final AIMessage) at flush.
    """

    def __init__(
        self,
        client: AgentMemoryClient,
        agent_id: str,
        invoker_id: str,
        *,
        namespace: str = "",
        ttl_seconds: float | None = None,
        max_history_messages: int | None = None,
        history_max_tokens: int | None = None,
    ) -> None:
        super().__init__()
        self._client = client
        self._agent_id = agent_id
        self._invoker_id = invoker_id
        self._namespace = namespace
        self._ttl = _resolve_ttl(ttl_seconds)
        self._max_history = _resolve_max_history(max_history_messages)
        self._history_max_tokens = _resolve_history_max_tokens(history_max_tokens)
        self._memory_saver = None  # Kept for compatibility; not used internally
        self._session_ids: dict[str, str] = {}
        self._initial_message_count: dict[str, int] = {}
        self._cached_messages: dict[str, list[BaseMessage]] = {}

    def _scoped_id(self, thread_id: str) -> str:
        if self._namespace:
            return f"{self._namespace}:{thread_id}"
        return thread_id

    async def aget_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        thread_id = config["configurable"]["thread_id"]
        config.setdefault("configurable", {}).setdefault("checkpoint_ns", "")

        # Short-circuit only when BOTH _cached_messages AND _session_ids are
        # populated. Bug #11 fix originally checked only _cached_messages, but
        # LangGraph calls aput before aget_tuple at turn boundaries to restore
        # the messages channel from prior checkpoint metadata. aput populates
        # _cached_messages without populating _session_ids, so checking only
        # _cached_messages would skip the load path; _session_ids would never
        # be repopulated and end-of-turn flush would silently return at
        # "if not session_id: return", losing the turn's new messages (Bug #13).
        if thread_id in self._cached_messages and thread_id in self._session_ids:
            cached = self._cached_messages[thread_id]
            session_id = self._session_ids.get(thread_id, "")
            checkpoint: Checkpoint = {
                "v": 1,
                "id": session_id,
                "ts": "",
                "channel_values": {"messages": list(cached)},
                "channel_versions": {"messages": len(cached)},
                "versions_seen": {},
            }
            return CheckpointTuple(
                config=config,
                checkpoint=checkpoint,
                metadata={"source": "load", "step": 0, "parents": {}},
                parent_config=None,
            )

        try:
            session_id = await self._client.get_or_create_session(
                self._scoped_id(thread_id), self._agent_id, self._invoker_id
            )
            self._session_ids[thread_id] = session_id

            session_info = await self._client.get_session(session_id)
            if session_info and _is_session_expired(session_info, self._ttl):
                logger.info(
                    "hybrid_checkpointer.session_expired",
                    extra={"thread_id": thread_id, "session_id": session_id},
                )
                return None

            chat_history = await self._client.get_chat_history(session_id, limit=1000)
            if not chat_history:
                logger.debug(
                    "hybrid_checkpointer.empty_history",
                    extra={"thread_id": thread_id},
                )
                return None

            merged = merge_chunked_odata(chat_history)
            all_messages = [odata_to_langchain(cm) for cm in merged]
            visible_messages = [m for m in all_messages if _is_user_visible(m)]

            if len(visible_messages) > self._max_history:
                visible_messages = visible_messages[-self._max_history :]

            visible_messages = _trim_to_token_budget(
                visible_messages, self._history_max_tokens
            )

            if not visible_messages:
                return None

            self._initial_message_count[thread_id] = len(visible_messages)
            self._cached_messages[thread_id] = list(visible_messages)

            logger.info(
                "hybrid_checkpointer.seeded",
                extra={
                    "thread_id": thread_id,
                    "session_id": session_id,
                    "message_count": len(visible_messages),
                },
            )
            checkpoint: Checkpoint = {
                "v": 1,
                "id": session_id,
                "ts": "",
                "channel_values": {"messages": visible_messages},
                "channel_versions": {"messages": len(visible_messages)},
                "versions_seen": {},
            }
            return CheckpointTuple(
                config=config,
                checkpoint=checkpoint,
                metadata={"source": "load", "step": 0, "parents": {}},
                parent_config=None,
            )

        except Exception:
            logger.warning(
                "hybrid_checkpointer.load_failed",
                extra={"thread_id": thread_id},
                exc_info=True,
            )
            return None

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: Optional[dict[str, Any]] = None,
    ) -> RunnableConfig:
        thread_id = config["configurable"]["thread_id"]
        messages = checkpoint.get("channel_values", {}).get("messages")
        if messages is not None:
            self._cached_messages[thread_id] = list(messages)
        return config

    async def flush(self, thread_id: str | None = None) -> None:
        threads = [thread_id] if thread_id else list(self._session_ids.keys())
        for tid in threads:
            await self._flush_thread(tid)

    async def _flush_thread(self, thread_id: str) -> None:
        session_id = self._session_ids.get(thread_id)
        if not session_id:
            return

        all_messages = self._cached_messages.get(thread_id, [])
        initial_count = self._initial_message_count.get(thread_id, 0)
        new_messages = all_messages[initial_count:]

        visible_new = [m for m in new_messages if _is_user_visible(m)]
        if not visible_new:
            self._cached_messages.pop(thread_id, None)
            self._initial_message_count.pop(thread_id, None)
            self._session_ids.pop(thread_id, None)
            return

        # Bug #12: split per-message HTTP calls so backend stamps distinct
        # createdAt timestamps. A single batched call would assign identical
        # createdAt to all rows, then $orderby=createdAt asc breaks the tie
        # by random GUID id, returning [HUMAN, AI] in 50/50 random order
        # and breaking dialogue causality on next turn's seed.
        persisted_count = 0
        flush_failed = False
        try:
            for msg in visible_new:
                chunks = langchain_to_odata(msg)
                try:
                    await self._client.add_chat_messages(session_id, chunks)
                    persisted_count += 1
                except Exception:
                    flush_failed = True
                    logger.error(
                        "hybrid_checkpointer.flush_failed",
                        extra={"thread_id": thread_id},
                        exc_info=True,
                    )
                    break
            if not flush_failed:
                logger.info(
                    "hybrid_checkpointer.flushed",
                    extra={
                        "thread_id": thread_id,
                        "session_id": session_id,
                        "persisted_count": persisted_count,
                    },
                )
        finally:
            self._cached_messages.pop(thread_id, None)
            self._initial_message_count.pop(thread_id, None)
            self._session_ids.pop(thread_id, None)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        pass

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        pass

    def get_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        import asyncio

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.aget_tuple(config))
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, self.aget_tuple(config)).result()

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: Optional[dict[str, Any]] = None,
    ) -> RunnableConfig:
        thread_id = config["configurable"]["thread_id"]
        messages = checkpoint.get("channel_values", {}).get("messages")
        if messages is not None:
            self._cached_messages[thread_id] = list(messages)
        return config

    def list(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> Iterator[CheckpointTuple]:
        if config:
            result = self.get_tuple(config)
            if result:
                yield result

    async def alist(
        self,
        config: Optional[RunnableConfig],
        *,
        filter: Optional[dict[str, Any]] = None,
        before: Optional[RunnableConfig] = None,
        limit: Optional[int] = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if config:
            result = await self.aget_tuple(config)
            if result:
                yield result

    @property
    def memory_saver(self) -> None:
        return None
