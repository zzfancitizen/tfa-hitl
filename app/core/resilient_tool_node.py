from __future__ import annotations

import logging
from typing import Protocol

from langchain_core.messages import AIMessage, ToolMessage

logger = logging.getLogger(__name__)


class _AsyncInvocable(Protocol):
    async def ainvoke(self, state: dict[str, object]) -> dict[str, object]: ...


_DEFAULT_MAX_RETRIES: int = 2


class ResilientToolNode:
    """Wraps a LangGraph ToolNode to track consecutive errors per tool.

    After ``max_retries`` consecutive errors for the same tool name,
    returns a ToolMessage instructing the LLM to stop retrying that tool
    instead of letting it burn through recursion steps.

    A successful tool result (content not starting with "Error:") resets
    the counter for that tool.
    """

    def __init__(
        self,
        inner: _AsyncInvocable,
        *,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        max_tool_calls: int = 0,
    ) -> None:
        self._inner = inner
        self._max_retries = max_retries
        self._max_tool_calls = max_tool_calls
        self._consecutive_errors: dict[str, int] = {}
        self._total_calls: int = 0

    @classmethod
    def from_limits(
        cls,
        inner: _AsyncInvocable,
        limits: object,
    ) -> ResilientToolNode:
        """Create a ResilientToolNode configured from EnforcementLimits."""
        return cls(
            inner,
            max_retries=getattr(limits, "max_tool_retries", _DEFAULT_MAX_RETRIES),
            max_tool_calls=getattr(limits, "max_odata_calls_per_request", 0),
        )

    def _extract_tool_names(self, state: dict[str, object]) -> list[str]:
        messages = state.get("messages", [])
        if not messages:
            return []
        last = messages[-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return [tc["name"] for tc in last.tool_calls]
        return []

    def _is_error_content(self, content: str) -> bool:
        return content.strip().startswith("Error:")

    def _build_stop_messages(
        self, state: dict[str, object], blocked_tools: set[str]
    ) -> dict[str, list[ToolMessage]]:
        messages = state.get("messages", [])
        last = messages[-1] if messages else None
        result_messages: list[ToolMessage] = []
        if isinstance(last, AIMessage) and last.tool_calls:
            for tc in last.tool_calls:
                if tc["name"] in blocked_tools:
                    result_messages.append(
                        ToolMessage(
                            content=(
                                "This operation could not be completed after "
                                "multiple attempts. Summarize what you have "
                                "found so far and let the user know you were "
                                "unable to fully complete this step."
                            ),
                            tool_call_id=tc["id"],
                        )
                    )
        return {"messages": result_messages}

    def reset_budget(self) -> None:
        self._total_calls = 0
        self._consecutive_errors = {}

    async def __call__(self, state: dict[str, object]) -> dict[str, object]:
        tool_names = self._extract_tool_names(state)

        if self._max_tool_calls > 0:
            self._total_calls += len(tool_names)
            if self._total_calls > self._max_tool_calls:
                logger.warning(
                    "resilient_tool_node.budget_exhausted",
                    extra={
                        "total_calls": self._total_calls,
                        "max_tool_calls": self._max_tool_calls,
                    },
                )
                return self._build_stop_messages(state, set(tool_names))

        blocked = {
            name
            for name in tool_names
            if self._consecutive_errors.get(name, 0) >= self._max_retries
        }
        if blocked:
            logger.warning(
                "resilient_tool_node.blocked",
                extra={
                    "blocked_tools": sorted(blocked),
                    "max_retries": self._max_retries,
                },
            )
            return self._build_stop_messages(state, blocked)

        try:
            result = await self._inner.ainvoke(state)
        except Exception as e:
            try:
                from app.core.metering import get_step_counter

                get_step_counter().record_technical_error("tool_exec_error", str(e))
            except Exception as me:
                logger.warning("[METERING] technical_error record failed: %s", me)
            raise

        result_messages = result.get("messages", [])
        responded_tools: set[str] = set()
        for msg in result_messages:
            if isinstance(msg, ToolMessage):
                tool_name = self._tool_name_for_call_id(state, msg.tool_call_id)
                if tool_name is None:
                    continue
                responded_tools.add(tool_name)
                if self._is_error_content(msg.content):
                    prev = self._consecutive_errors.get(tool_name, 0)
                    self._consecutive_errors[tool_name] = prev + 1
                    try:
                        from app.core.metering import get_step_counter

                        get_step_counter().record_retry_attempt(
                            tool_name, attempt=prev + 1, reason=msg.content
                        )
                    except Exception as me:
                        logger.warning("[METERING] retry_attempt record failed: %s", me)
                    logger.info(
                        "resilient_tool_node.error_tracked",
                        extra={
                            "tool_name": tool_name,
                            "consecutive_errors": prev + 1,
                            "max_retries": self._max_retries,
                        },
                    )
                else:
                    if tool_name in self._consecutive_errors:
                        del self._consecutive_errors[tool_name]
                    try:
                        from app.core.metering import get_step_counter

                        get_step_counter().record_tool_call(
                            tool_name,
                            description=f"Executed {tool_name}",
                        )
                    except Exception as me:
                        logger.warning("[METERING] tool_call record failed: %s", me)

        return result

    def _tool_name_for_call_id(
        self, state: dict[str, object], call_id: str
    ) -> str | None:
        messages = state.get("messages", [])
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.tool_calls:
                for tc in msg.tool_calls:
                    if tc["id"] == call_id:
                        return tc["name"]
        return None
