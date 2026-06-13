from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.providers.mcp.auth import McpTokenProvider
from app.providers.mcp.errors import McpToolError
from app.providers.mcp.tool_schema import McpToolSchema

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_MAX_RETRIES = 2
_RETRY_DELAY_SECONDS = 1.0
_DEFAULT_TOOL_TIMEOUT_SECONDS: float = 60.0


def _summarize_response_for_log(text: str) -> dict[str, object]:
    """Render a structural summary of an MCP response body for logging.

    Returns shape (``list`` / ``object`` / ``text``), record count, and
    field names — never values. Treasury responses contain deal amounts,
    counterparty names, and other PII / commercially sensitive data, so
    the previous practice of logging ``text[:2000]`` raw is a leak the
    moment DEBUG is enabled in any environment.
    """
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return {"shape": "text", "length": len(text)}

    if isinstance(parsed, dict) and "value" in parsed:
        envelope = parsed["value"]
        if isinstance(envelope, list):
            first_keys: list[str] = []
            if envelope and isinstance(envelope[0], dict):
                first_keys = list(envelope[0].keys())
            return {
                "shape": "list",
                "count": len(envelope),
                "first_record_keys": first_keys,
            }
        if isinstance(envelope, dict):
            return {"shape": "object", "keys": list(envelope.keys())}

    if isinstance(parsed, dict):
        return {"shape": "object", "keys": list(parsed.keys())}

    return {"shape": "text", "length": len(text)}


def _resolve_tool_timeout() -> float:
    env_value = os.environ.get("MCP_TOOL_TIMEOUT_SECONDS")
    if env_value:
        try:
            return float(env_value)
        except ValueError:
            pass
    return _DEFAULT_TOOL_TIMEOUT_SECONDS


class _NoOutputValidationDict(dict):  # type: ignore[type-arg]
    """A dict subclass whose ``__setitem__`` is a no-op.

    The MCP Python SDK (``mcp.client.session.ClientSession``) populates
    ``session._tool_output_schemas`` from the server's tool schemas when the
    session initializes. Once populated, every ``call_tool`` response is
    validated against the registered schema. Some treasury MCP servers
    (notably TreaFinMCP V4) emit responses that are valid OData but do not
    strictly match the JSON schema published in their tool list. We swap
    in this no-op dict so the SDK silently drops every schema registration
    attempt — server responses then pass through unvalidated, which is what
    we want for OData-shaped payloads.

    Verified against ``mcp >= 1.0`` SDK shape (the ``_tool_output_schemas``
    attribute name is private and SDK-internal). If a future SDK upgrade
    moves or renames this attribute, the swap silently becomes a no-op
    rather than crashing — re-validate on upgrade.
    """

    def __setitem__(self, key: object, value: object) -> None:
        return None


@contextlib.asynccontextmanager
async def _create_session(
    token_provider: McpTokenProvider,
) -> AsyncIterator[ClientSession]:
    server_url = token_provider.get_server_url()
    headers = token_provider.get_auth_headers()
    async with streamablehttp_client(server_url, headers=headers) as (
        read,
        write,
        _,
    ):
        async with ClientSession(read, write) as session:
            await session.initialize()
            session._tool_output_schemas = _NoOutputValidationDict()
            yield session


class McpClient:
    def __init__(self, *, token_provider: McpTokenProvider) -> None:
        self._token_provider = token_provider
        self._tool_timeout = _resolve_tool_timeout()
        self._cached_schemas: tuple[McpToolSchema, ...] = ()
        self._pool_lock = asyncio.Lock()
        self._pooled_stack: contextlib.AsyncExitStack | None = None
        self._pooled_session: ClientSession | None = None

    @property
    def tool_schemas(self) -> tuple[McpToolSchema, ...]:
        return self._cached_schemas

    async def _get_pooled_session(self) -> ClientSession:
        async with self._pool_lock:
            if self._pooled_session is not None:
                return self._pooled_session
            stack = contextlib.AsyncExitStack()
            try:
                server_url = self._token_provider.get_server_url()
                headers = self._token_provider.get_auth_headers()
                transport = await stack.enter_async_context(
                    streamablehttp_client(server_url, headers=headers)
                )
                read, write, _ = transport
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                session._tool_output_schemas = _NoOutputValidationDict()
            except BaseException:
                await stack.aclose()
                raise
            self._pooled_stack = stack
            self._pooled_session = session
            return session

    async def _invalidate_pool(self) -> None:
        async with self._pool_lock:
            stack = self._pooled_stack
            self._pooled_session = None
            self._pooled_stack = None
        if stack is not None:
            with contextlib.suppress(Exception):
                await stack.aclose()

    async def close(self) -> None:
        await self._invalidate_pool()

    async def discover_tools_isolated(self) -> tuple[McpToolSchema, ...]:
        """Discover tools using a short-lived session (no pooling).

        Use when calling from a foreign event loop (e.g. ThreadPoolExecutor +
        asyncio.run) where a pooled session would outlive the loop and cause
        cancel-scope errors on cleanup.
        """
        logger.info(
            "mcp.discover_tools.start",
            extra={"server_url": self._token_provider.get_server_url()},
        )
        try:
            async with _create_session(self._token_provider) as session:
                result = await session.list_tools()
        except McpToolError:
            raise
        except Exception as exc:
            logger.error(
                "mcp.discover_tools.error",
                extra={
                    "server_url": self._token_provider.get_server_url(),
                    "error": str(exc)[:500],
                },
            )
            raise McpToolError(tool_name="list_tools", detail=str(exc)) from exc

        schemas = tuple(
            McpToolSchema(
                name=t.name,
                description=t.description or "",
                input_schema=t.inputSchema or {},
            )
            for t in result.tools
        )
        self._cached_schemas = schemas
        logger.info(
            "mcp.discover_tools.success",
            extra={
                "tool_count": len(schemas),
                "tool_names": [s.name for s in schemas],
            },
        )
        return schemas

    async def discover_tools(self) -> tuple[McpToolSchema, ...]:
        logger.info(
            "mcp.discover_tools.start",
            extra={"server_url": self._token_provider.get_server_url()},
        )
        try:
            session = await self._get_pooled_session()
            result = await session.list_tools()
        except McpToolError:
            raise
        except Exception as exc:
            await self._invalidate_pool()
            logger.error(
                "mcp.discover_tools.error",
                extra={
                    "server_url": self._token_provider.get_server_url(),
                    "error": str(exc)[:500],
                },
            )
            raise McpToolError(tool_name="list_tools", detail=str(exc)) from exc

        schemas = tuple(
            McpToolSchema(
                name=t.name,
                description=t.description or "",
                input_schema=t.inputSchema or {},
            )
            for t in result.tools
        )
        self._cached_schemas = schemas

        logger.info(
            "mcp.discover_tools.success",
            extra={
                "tool_count": len(schemas),
                "tool_names": [s.name for s in schemas],
            },
        )
        return schemas

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, object],
    ) -> str:
        logger.info(
            "mcp.call_tool.start",
            extra={
                "tool_name": tool_name,
                "arguments": {
                    k: v[:100] if isinstance(v, str) else v
                    for k, v in arguments.items()
                },
            },
        )
        start = time.monotonic()

        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                session = await self._get_pooled_session()
                result = await asyncio.wait_for(
                    session.call_tool(tool_name, arguments),
                    timeout=self._tool_timeout,
                )
                break
            except McpToolError:
                raise
            except asyncio.TimeoutError:
                last_exc = asyncio.TimeoutError(
                    f"MCP call to '{tool_name}' timed out after {self._tool_timeout}s"
                )
                await self._invalidate_pool()
                elapsed = time.monotonic() - start
                if attempt < _MAX_RETRIES:
                    logger.warning(
                        "mcp.call_tool.timeout",
                        extra={
                            "tool_name": tool_name,
                            "attempt": attempt + 1,
                            "max_retries": _MAX_RETRIES,
                            "timeout_seconds": self._tool_timeout,
                            "elapsed_seconds": round(elapsed, 3),
                        },
                    )
                    await asyncio.sleep(_RETRY_DELAY_SECONDS)
                    continue
                logger.error(
                    "mcp.call_tool.timeout_exhausted",
                    extra={
                        "tool_name": tool_name,
                        "timeout_seconds": self._tool_timeout,
                        "elapsed_seconds": round(elapsed, 3),
                    },
                )
                raise McpToolError(
                    tool_name=tool_name,
                    detail=f"timed out after {self._tool_timeout}s",
                ) from last_exc
            except Exception as exc:
                last_exc = exc
                await self._invalidate_pool()
                elapsed = time.monotonic() - start
                if attempt < _MAX_RETRIES:
                    logger.warning(
                        "mcp.call_tool.retry",
                        extra={
                            "tool_name": tool_name,
                            "attempt": attempt + 1,
                            "max_retries": _MAX_RETRIES,
                            "error": str(exc)[:500],
                            "elapsed_seconds": round(elapsed, 3),
                        },
                    )
                    await asyncio.sleep(_RETRY_DELAY_SECONDS)
                    continue
                logger.error(
                    "mcp.call_tool.error",
                    extra={
                        "tool_name": tool_name,
                        "error": str(exc)[:500],
                        "elapsed_seconds": round(elapsed, 3),
                    },
                )
                raise McpToolError(tool_name=tool_name, detail=str(exc)) from exc
        else:
            raise McpToolError(tool_name=tool_name, detail=str(last_exc))

        elapsed = time.monotonic() - start

        if result.isError:
            error_text = result.content[0].text if result.content else "unknown error"
            logger.error(
                "mcp.call_tool.error",
                extra={
                    "tool_name": tool_name,
                    "error": error_text[:500],
                    "elapsed_seconds": round(elapsed, 3),
                },
            )
            raise McpToolError(tool_name=tool_name, detail=error_text)

        if not result.content:
            logger.error(
                "mcp.call_tool.error",
                extra={
                    "tool_name": tool_name,
                    "error": "empty content in response",
                    "elapsed_seconds": round(elapsed, 3),
                },
            )
            raise McpToolError(tool_name=tool_name, detail="empty content in response")

        text = result.content[0].text

        logger.debug(
            "mcp.call_tool.response",
            extra={
                "tool_name": tool_name,
                "response_length": len(text),
                "elapsed_seconds": round(elapsed, 3),
                "response_summary": _summarize_response_for_log(text),
            },
        )
        logger.info(
            "mcp.call_tool.success",
            extra={
                "tool_name": tool_name,
                "result_length": len(text),
                "elapsed_seconds": round(elapsed, 3),
            },
        )
        return text
