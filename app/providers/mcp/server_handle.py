from __future__ import annotations

import asyncio
import concurrent.futures
import logging
from dataclasses import dataclass

from langchain_core.tools import BaseTool

from app.providers.mcp.auth import DestinationTokenProvider
from app.providers.mcp.client import McpClient
from app.providers.mcp.config import McpServerConfig
from app.providers.mcp.destination import DestinationBinding
from app.providers.mcp.tool_factory import build_mcp_langchain_tools
from app.providers.mcp.tool_schema import McpToolSchema

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ServerHandle:
    config: McpServerConfig
    client: McpClient
    schemas: tuple[McpToolSchema, ...]
    lc_tools: tuple[BaseTool, ...]


def _filter_schemas(
    schemas: tuple[McpToolSchema, ...],
    *,
    include: tuple[str, ...],
    exclude: tuple[str, ...],
) -> tuple[McpToolSchema, ...]:
    if include:
        wanted = set(include)
        return tuple(s for s in schemas if s.name in wanted)
    if exclude:
        unwanted = set(exclude)
        return tuple(s for s in schemas if s.name not in unwanted)
    return schemas


def _discover_schemas(client: McpClient) -> tuple[McpToolSchema, ...]:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, client.discover_tools_isolated()).result(
                timeout=30
            )
    return asyncio.run(client.discover_tools_isolated())


def build_server_handle(
    config: McpServerConfig,
    *,
    binding: DestinationBinding,
) -> ServerHandle | None:
    """Build a ServerHandle for one MCP server.

    Returns None when the server is disabled, or when discover fails
    (graceful degradation: a single unreachable server must not break
    the rest of the agent).
    """
    if not config.enabled:
        logger.info(
            "mcp.server_handle.skipped_disabled",
            extra={"server_name": config.name},
        )
        return None

    try:
        token_provider = DestinationTokenProvider(
            binding=binding,
            destination_name=config.destination,
            server_id=config.server_id,
        )
        client = McpClient(token_provider=token_provider)
        all_schemas = _discover_schemas(client)
    except Exception as exc:
        logger.warning(
            "mcp.server_handle.discover_failed",
            extra={
                "server_name": config.name,
                "error": str(exc)[:500],
            },
        )
        return None

    schemas = _filter_schemas(
        all_schemas,
        include=config.tools.include,
        exclude=config.tools.exclude,
    )
    lc_tools = build_mcp_langchain_tools(
        client=client,
        schemas=schemas,
        server_name=config.name,
    )
    logger.info(
        "mcp.server_handle.created",
        extra={
            "server_name": config.name,
            "discovered_count": len(all_schemas),
            "exposed_count": len(schemas),
        },
    )
    return ServerHandle(
        config=config,
        client=client,
        schemas=schemas,
        lc_tools=lc_tools,
    )
