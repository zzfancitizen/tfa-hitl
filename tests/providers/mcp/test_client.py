from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.providers.mcp.auth import McpTokenProvider
from app.providers.mcp.client import McpClient
from app.providers.mcp.errors import McpToolError
from app.providers.mcp.tool_schema import McpToolSchema


class _FakeTokenProvider:
    def __init__(
        self,
        server_url: str = "https://example.com/mcp",
        auth_token: str = "tok",
    ) -> None:
        self._server_url = server_url
        self._auth_token = auth_token

    def get_server_url(self) -> str:
        return self._server_url

    def get_auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._auth_token}"}


def _make_provider(
    server_url: str = "https://example.com/mcp",
    auth_token: str = "tok",
) -> _FakeTokenProvider:
    return _FakeTokenProvider(server_url=server_url, auth_token=auth_token)


class TestFakeTokenProviderImplementsProtocol:
    def test_satisfies_protocol(self) -> None:
        provider = _make_provider()
        assert isinstance(provider, McpTokenProvider)


def _make_tool(
    name: str = "list_instruments",
    description: str = "List instruments",
    input_schema: dict[str, object] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        description=description,
        inputSchema=input_schema or {"type": "object", "properties": {}},
    )


def _make_call_result(
    text: str = '{"value": []}',
    is_error: bool = False,
) -> SimpleNamespace:
    content_item = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[content_item], isError=is_error)


def _mock_session(
    tools: list[SimpleNamespace] | None = None,
    call_result: SimpleNamespace | None = None,
) -> AsyncMock:
    session = AsyncMock()
    session.initialize = AsyncMock()
    session.list_tools = AsyncMock(return_value=SimpleNamespace(tools=tools or []))
    session.call_tool = AsyncMock(return_value=call_result or _make_call_result())
    session._tool_output_schemas = {}
    return session


def _patch_pooled_session(session: AsyncMock):
    """Patch _get_pooled_session to return a pre-built mock session."""
    return patch.object(
        McpClient,
        "_get_pooled_session",
        new_callable=lambda: lambda self: AsyncMock(return_value=session),
    )


class TestDiscoverTools:
    @pytest.mark.asyncio
    async def test_returns_cached_schemas(self) -> None:
        tool = _make_tool(
            "get_metadata",
            "Get metadata",
            {"type": "object", "properties": {"entity": {"type": "string"}}},
        )
        session = _mock_session(tools=[tool])

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            schemas = await client.discover_tools()

        assert len(schemas) == 1
        assert schemas[0].name == "get_metadata"
        assert schemas[0].description == "Get metadata"
        assert isinstance(schemas[0], McpToolSchema)

    @pytest.mark.asyncio
    async def test_discovers_multiple_tools(self) -> None:
        tools = [_make_tool("tool_a"), _make_tool("tool_b"), _make_tool("tool_c")]
        session = _mock_session(tools=tools)

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            schemas = await client.discover_tools()

        assert len(schemas) == 3
        names = {s.name for s in schemas}
        assert names == {"tool_a", "tool_b", "tool_c"}

    @pytest.mark.asyncio
    async def test_raises_on_connection_error(self) -> None:
        client = McpClient(
            token_provider=_make_provider(server_url="https://bad.example.com/mcp")
        )
        with patch.object(
            client,
            "_get_pooled_session",
            side_effect=Exception("connection refused"),
        ):
            with pytest.raises(McpToolError, match="connection refused"):
                await client.discover_tools()


class TestCallTool:
    @pytest.mark.asyncio
    async def test_returns_text_content(self) -> None:
        result = _make_call_result(text='{"value": [{"id": 1}]}')
        session = _mock_session(call_result=result)

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            text = await client.call_tool(
                "list_instruments", {"filter": "CompanyCode eq '1000'"}
            )

        assert json.loads(text) == {"value": [{"id": 1}]}

    @pytest.mark.asyncio
    async def test_raises_on_error_result(self) -> None:
        result = _make_call_result(text="something went wrong", is_error=True)
        session = _mock_session(call_result=result)

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            with pytest.raises(McpToolError, match="something went wrong"):
                await client.call_tool("list_instruments", {})

    @pytest.mark.asyncio
    async def test_raises_on_empty_content(self) -> None:
        result = SimpleNamespace(content=[], isError=False)
        session = _mock_session(call_result=result)
        session.call_tool = AsyncMock(return_value=result)

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            with pytest.raises(McpToolError, match="empty"):
                await client.call_tool("list_instruments", {})

    @pytest.mark.asyncio
    async def test_passes_arguments_to_session(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool("my_tool", {"key": "val"})

        session.call_tool.assert_called_once_with("my_tool", {"key": "val"})

    @pytest.mark.asyncio
    async def test_raises_on_connection_error(self) -> None:
        client = McpClient(token_provider=_make_provider())

        call_count = 0

        async def _failing_pool() -> None:
            nonlocal call_count
            call_count += 1
            raise Exception("timeout")

        with patch.object(client, "_get_pooled_session", side_effect=_failing_pool):
            with patch.object(client, "_invalidate_pool", new_callable=AsyncMock):
                with pytest.raises(McpToolError, match="timeout"):
                    await client.call_tool("any_tool", {})

    @pytest.mark.asyncio
    async def test_preserves_datetime_wrapper_in_arguments(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool(
                "list_v2",
                {
                    "p_keydate_generic": "datetime'2026-04-21T00:00:00'",
                    "filter": "CompanyCode eq '1010'",
                },
            )

        session.call_tool.assert_called_once_with(
            "list_v2",
            {
                "p_keydate_generic": "datetime'2026-04-21T00:00:00'",
                "filter": "CompanyCode eq '1010'",
            },
        )

    @pytest.mark.asyncio
    async def test_retries_on_transient_error_then_succeeds(self) -> None:
        good_result = _make_call_result(text='{"deals": []}')
        session_fail = _mock_session()
        session_fail.call_tool = AsyncMock(
            side_effect=ExceptionGroup("TaskGroup", [Exception("ClosedResourceError")])
        )
        session_ok = _mock_session(call_result=good_result)

        call_count = 0

        async def _rotating_pool():
            nonlocal call_count
            call_count += 1
            return session_fail if call_count == 1 else session_ok

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", side_effect=_rotating_pool):
            with patch.object(client, "_invalidate_pool", new_callable=AsyncMock):
                text = await client.call_tool("some_tool", {"key": "val"})

        assert json.loads(text) == {"deals": []}
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_raises_after_max_retries_exhausted(self) -> None:
        session = _mock_session()
        session.call_tool = AsyncMock(
            side_effect=ExceptionGroup("TaskGroup", [Exception("ClosedResourceError")])
        )

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            with patch.object(client, "_invalidate_pool", new_callable=AsyncMock):
                with pytest.raises(McpToolError, match="TaskGroup"):
                    await client.call_tool("some_tool", {})

    @pytest.mark.asyncio
    async def test_does_not_retry_mcp_tool_error(self) -> None:
        error_result = _make_call_result(text="bad request", is_error=True)
        session = _mock_session()
        session.call_tool = AsyncMock(return_value=error_result)

        client = McpClient(token_provider=_make_provider())
        with patch.object(
            client, "_get_pooled_session", return_value=session
        ) as mock_pool:
            with pytest.raises(McpToolError, match="bad request"):
                await client.call_tool("some_tool", {})

        mock_pool.assert_called_once()

    @pytest.mark.asyncio
    async def test_passes_int_args_unchanged(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool("list_v4", {"top": 10})

        session.call_tool.assert_called_once_with("list_v4", {"top": 10})

    @pytest.mark.asyncio
    async def test_passes_float_args_unchanged(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool("create_main_flow", {"fintransflowpaytamt": 1.23})

        session.call_tool.assert_called_once_with(
            "create_main_flow", {"fintransflowpaytamt": 1.23}
        )

    @pytest.mark.asyncio
    async def test_passes_bool_args_unchanged(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool(
                "create_main_flow", {"flowcalcdateisexclusive": False}
            )

        session.call_tool.assert_called_once_with(
            "create_main_flow", {"flowcalcdateisexclusive": False}
        )

    @pytest.mark.asyncio
    async def test_passes_list_args_unchanged(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool("create_main_flow", {"sap_messages": []})

        session.call_tool.assert_called_once_with(
            "create_main_flow", {"sap_messages": []}
        )

    @pytest.mark.asyncio
    async def test_passes_mixed_typed_args_unchanged(self) -> None:
        session = _mock_session()

        client = McpClient(token_provider=_make_provider())
        mixed_args = {
            "companycode": "1010",
            "fintransflowpaytamt": 1.23,
            "fintransflowpositionamount": 1.23,
            "flowcalcdateisexclusive": False,
            "fintranspaytrateinpercent": 100,
            "sap_messages": [],
        }
        with patch.object(client, "_get_pooled_session", return_value=session):
            await client.call_tool("create_main_flow", mixed_args)

        session.call_tool.assert_called_once_with("create_main_flow", mixed_args)

    @pytest.mark.asyncio
    async def test_raises_on_timeout(self) -> None:
        session = _mock_session()

        async def _hang(*_args, **_kwargs):
            await asyncio.sleep(9999)

        session.call_tool = _hang

        client = McpClient(token_provider=_make_provider())
        client._tool_timeout = 0.05
        with patch.object(client, "_get_pooled_session", return_value=session):
            with patch.object(client, "_invalidate_pool", new_callable=AsyncMock):
                with pytest.raises(McpToolError, match="timed out"):
                    await client.call_tool("slow_tool", {})

    @pytest.mark.asyncio
    async def test_retries_on_timeout_then_succeeds(self) -> None:
        good_result = _make_call_result(text='{"ok": true}')
        session_hang = _mock_session()

        async def _hang(*_args, **_kwargs):
            await asyncio.sleep(9999)

        session_hang.call_tool = _hang
        session_ok = _mock_session(call_result=good_result)

        call_count = 0

        async def _rotating_pool():
            nonlocal call_count
            call_count += 1
            return session_hang if call_count == 1 else session_ok

        client = McpClient(token_provider=_make_provider())
        client._tool_timeout = 0.05
        with patch.object(client, "_get_pooled_session", side_effect=_rotating_pool):
            with patch.object(client, "_invalidate_pool", new_callable=AsyncMock):
                text = await client.call_tool("some_tool", {"key": "val"})

        assert json.loads(text) == {"ok": True}
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_invalidates_pool_on_timeout(self) -> None:
        session = _mock_session()

        async def _hang(*_args, **_kwargs):
            await asyncio.sleep(9999)

        session.call_tool = _hang

        client = McpClient(token_provider=_make_provider())
        client._tool_timeout = 0.05
        with patch.object(client, "_get_pooled_session", return_value=session):
            with patch.object(
                client, "_invalidate_pool", new_callable=AsyncMock
            ) as mock_inv:
                with pytest.raises(McpToolError):
                    await client.call_tool("slow_tool", {})

        assert mock_inv.call_count >= 1


def _async_cm(session: AsyncMock):
    """Create a mock async context manager that yields the session."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _cm(*_args, **_kwargs):
        yield session

    return _cm


class TestDiscoverToolsIsolated:
    @pytest.mark.asyncio
    async def test_returns_schemas_without_pooling(self) -> None:
        tool = _make_tool("get_metadata", "Get metadata")
        session = _mock_session(tools=[tool])

        client = McpClient(token_provider=_make_provider())
        with patch(
            "app.providers.mcp.client._create_session",
            new=_async_cm(session),
        ):
            schemas = await client.discover_tools_isolated()

        assert len(schemas) == 1
        assert schemas[0].name == "get_metadata"
        assert client._pooled_session is None

    @pytest.mark.asyncio
    async def test_caches_schemas_on_client(self) -> None:
        tool = _make_tool("tool_x", "Tool X")
        session = _mock_session(tools=[tool])

        client = McpClient(token_provider=_make_provider())
        with patch(
            "app.providers.mcp.client._create_session",
            new=_async_cm(session),
        ):
            await client.discover_tools_isolated()

        assert client.tool_schemas[0].name == "tool_x"

    @pytest.mark.asyncio
    async def test_raises_on_connection_error(self) -> None:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _failing_cm(*_args, **_kwargs):
            raise Exception("connection refused")
            yield  # noqa: RUF027

        client = McpClient(token_provider=_make_provider())
        with patch(
            "app.providers.mcp.client._create_session",
            new=_failing_cm,
        ):
            with pytest.raises(McpToolError, match="connection refused"):
                await client.discover_tools_isolated()


class TestSessionPooling:
    @pytest.mark.asyncio
    async def test_reuses_session_across_calls(self) -> None:
        session = _mock_session()
        create_count = 0

        async def _counting_get():
            nonlocal create_count
            create_count += 1
            return session

        client = McpClient(token_provider=_make_provider())
        with patch.object(client, "_get_pooled_session", side_effect=_counting_get):
            await client.call_tool("tool_a", {})
            await client.call_tool("tool_b", {})

        assert create_count == 2

    @pytest.mark.asyncio
    async def test_invalidate_clears_session(self) -> None:
        client = McpClient(token_provider=_make_provider())
        client._pooled_session = AsyncMock()
        client._pooled_stack = AsyncMock()
        client._pooled_stack.aclose = AsyncMock()

        await client._invalidate_pool()

        assert client._pooled_session is None
        assert client._pooled_stack is None

    @pytest.mark.asyncio
    async def test_close_calls_invalidate(self) -> None:
        client = McpClient(token_provider=_make_provider())
        with patch.object(
            client, "_invalidate_pool", new_callable=AsyncMock
        ) as mock_inv:
            await client.close()
        mock_inv.assert_called_once()
