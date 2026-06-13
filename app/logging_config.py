"""
Structured logging configuration.

Provides:
- StructuredFormatter: renders extra={} fields as inline key=value pairs
- truncate(): caps large strings at 500 chars to keep logs readable
"""

from __future__ import annotations

import logging

# Standard LogRecord attributes to exclude from the extra suffix
_STANDARD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "taskName",
    }
)

_TRUNCATE_MAX = 500


def truncate(value: str | None, max_len: int = _TRUNCATE_MAX) -> str:
    """Return value truncated to max_len characters. None becomes empty string."""
    if value is None:
        return ""
    s = str(value)
    return s[:max_len]


class StructuredFormatter(logging.Formatter):
    """Logging formatter that appends extra fields as inline key=value pairs.

    Example output:
        12:34:56 INFO     app.agent_executor — request.received context_id=abc task_id=t-1 user_input=Show cash...
    """

    def __init__(
        self,
        fmt: str = "%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt: str = "%H:%M:%S",
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras = {
            k: v
            for k, v in record.__dict__.items()
            if k not in _STANDARD_ATTRS and not k.startswith("_")
        }
        if not extras:
            return base
        suffix = " ".join(
            f"{k}={str(v).replace(chr(10), ' ').replace(chr(13), ' ')}"
            for k, v in extras.items()
        )
        return f"{base} {suffix}"
