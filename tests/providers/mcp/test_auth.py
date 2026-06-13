from __future__ import annotations

import time
from unittest.mock import MagicMock, patch


from app.providers.mcp.auth import DestinationTokenProvider, McpTokenProvider
from app.providers.mcp.destination import DestinationBinding, ResolvedMcpDestination


def _make_binding() -> DestinationBinding:
    return DestinationBinding(
        clientid="cid",
        clientsecret="csecret",
        url="https://auth.example.com",
        uri="https://dest.example.com",
    )


def _make_resolved(
    base_url: str = "https://mcp-hub.example.com/api/mcp-service/v1/mcp",
    auth_token: str = "mcp-tok-123",
) -> ResolvedMcpDestination:
    return ResolvedMcpDestination(base_url=base_url, auth_token=auth_token)


def _make_jwt(exp_offset: int = 3600) -> str:
    import base64
    import json

    header = base64.urlsafe_b64encode(json.dumps({"alg": "RS256"}).encode()).rstrip(
        b"="
    )
    payload = base64.urlsafe_b64encode(
        json.dumps({"exp": int(time.time()) + exp_offset}).encode()
    ).rstrip(b"=")
    signature = base64.urlsafe_b64encode(b"fake-sig").rstrip(b"=")
    return f"{header.decode()}.{payload.decode()}.{signature.decode()}"


class TestDestinationTokenProviderProtocol:
    def test_implements_protocol(self) -> None:
        provider = DestinationTokenProvider(
            binding=_make_binding(),
            destination_name="MCP_HUB",
            server_id="abc-123",
        )
        assert isinstance(provider, McpTokenProvider)


class TestDestinationTokenProviderServerUrl:
    def test_constructs_url_from_resolved_base_and_server_id(self) -> None:
        resolved = _make_resolved(
            base_url="https://hub.example.com/api/mcp-service/v1/mcp"
        )
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                return_value=resolved,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv-id-456",
            )
            url = provider.get_server_url()

        assert url == "https://hub.example.com/api/mcp-service/v1/mcp/srv-id-456"

    def test_strips_trailing_slash_from_base_url(self) -> None:
        resolved = _make_resolved(base_url="https://hub.example.com/mcp/")
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                return_value=resolved,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="id-1",
            )
            url = provider.get_server_url()

        assert url == "https://hub.example.com/mcp/id-1"


class TestDestinationTokenProviderAuthHeaders:
    def test_returns_bearer_token(self) -> None:
        jwt_token = _make_jwt(exp_offset=3600)
        resolved = _make_resolved(auth_token=jwt_token)
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                return_value=resolved,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv",
            )
            headers = provider.get_auth_headers()

        assert headers == {"Authorization": f"Bearer {jwt_token}"}

    def test_caches_token_across_calls(self) -> None:
        jwt_token = _make_jwt(exp_offset=3600)
        resolved = _make_resolved(auth_token=jwt_token)
        mock_fetch_token = MagicMock(return_value="dest-tok")
        mock_fetch_config = MagicMock(return_value=resolved)
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                mock_fetch_token,
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                mock_fetch_config,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv",
            )
            provider.get_auth_headers()
            provider.get_auth_headers()
            provider.get_auth_headers()

        assert mock_fetch_config.call_count == 1

    def test_refreshes_when_token_expired(self) -> None:
        expired_jwt = _make_jwt(exp_offset=-10)
        fresh_jwt = _make_jwt(exp_offset=3600)
        resolved_expired = _make_resolved(auth_token=expired_jwt)
        resolved_fresh = _make_resolved(auth_token=fresh_jwt)

        mock_fetch_config = MagicMock(side_effect=[resolved_expired, resolved_fresh])
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                mock_fetch_config,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv",
            )
            headers = provider.get_auth_headers()

        assert headers == {"Authorization": f"Bearer {fresh_jwt}"}
        assert mock_fetch_config.call_count == 2

    def test_refreshes_when_near_expiry(self) -> None:
        near_expiry_jwt = _make_jwt(exp_offset=30)
        fresh_jwt = _make_jwt(exp_offset=3600)
        resolved_near = _make_resolved(auth_token=near_expiry_jwt)
        resolved_fresh = _make_resolved(auth_token=fresh_jwt)

        mock_fetch_config = MagicMock(side_effect=[resolved_near, resolved_fresh])
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                mock_fetch_config,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv",
            )
            headers = provider.get_auth_headers()

        assert headers == {"Authorization": f"Bearer {fresh_jwt}"}

    def test_handles_opaque_non_jwt_token(self) -> None:
        resolved = _make_resolved(auth_token="opaque-not-a-jwt")
        mock_fetch_config = MagicMock(return_value=resolved)
        with (
            patch(
                "app.providers.mcp.auth.fetch_destination_service_token",
                return_value="dest-tok",
            ),
            patch(
                "app.providers.mcp.auth.fetch_destination_config",
                mock_fetch_config,
            ),
        ):
            provider = DestinationTokenProvider(
                binding=_make_binding(),
                destination_name="MCP_HUB",
                server_id="srv",
            )
            headers = provider.get_auth_headers()

        assert headers == {"Authorization": "Bearer opaque-not-a-jwt"}
