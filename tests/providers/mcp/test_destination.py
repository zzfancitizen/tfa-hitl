from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.providers.mcp.destination import (
    DestinationBinding,
    read_destination_binding,
)


class TestDestinationBinding:
    def test_is_frozen(self) -> None:
        binding = DestinationBinding(
            clientid="cid",
            clientsecret="csecret",
            url="https://auth.example.com",
            uri="https://dest.example.com",
        )
        with pytest.raises(Exception):
            binding.clientid = "other"  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(Exception):
            DestinationBinding(
                clientid="cid",
                clientsecret="csecret",
                url="https://auth.example.com",
                uri="https://dest.example.com",
                extra="nope",  # type: ignore[call-arg]
            )


class TestReadDestinationBindingFromFiles:
    def test_reads_all_fields_from_directory(self, tmp_path: Path) -> None:
        instance_dir = tmp_path / "my-instance"
        instance_dir.mkdir()
        (instance_dir / "clientid").write_text("file-cid\n")
        (instance_dir / "clientsecret").write_text("file-secret\n")
        (instance_dir / "url").write_text("https://auth.file.com\n")
        (instance_dir / "uri").write_text("https://dest.file.com\n")

        binding = read_destination_binding(
            "my-instance", binding_base_path=str(tmp_path)
        )

        assert binding.clientid == "file-cid"
        assert binding.clientsecret == "file-secret"
        assert binding.url == "https://auth.file.com"
        assert binding.uri == "https://dest.file.com"

    def test_strips_whitespace_from_file_contents(self, tmp_path: Path) -> None:
        instance_dir = tmp_path / "inst"
        instance_dir.mkdir()
        (instance_dir / "clientid").write_text("  cid  \n")
        (instance_dir / "clientsecret").write_text("  secret  \n")
        (instance_dir / "url").write_text("  https://a.com  \n")
        (instance_dir / "uri").write_text("  https://b.com  \n")

        binding = read_destination_binding("inst", binding_base_path=str(tmp_path))

        assert binding.clientid == "cid"
        assert binding.clientsecret == "secret"


class TestReadDestinationBindingFromEnvVars:
    def test_falls_back_to_env_vars(self, tmp_path: Path) -> None:
        env = {
            "DESTINATION_CLIENT_ID": "env-cid",
            "DESTINATION_CLIENT_SECRET": "env-secret",
            "DESTINATION_AUTH_URL": "https://auth.env.com",
            "DESTINATION_BASE_URL": "https://dest.env.com",
        }
        with patch.dict("os.environ", env, clear=False):
            binding = read_destination_binding(
                "nonexistent", binding_base_path=str(tmp_path)
            )

        assert binding.clientid == "env-cid"
        assert binding.clientsecret == "env-secret"
        assert binding.url == "https://auth.env.com"
        assert binding.uri == "https://dest.env.com"

    def test_raises_when_env_vars_missing(self, tmp_path: Path) -> None:
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(ValueError, match="Destination credentials not found"):
                read_destination_binding("nonexistent", binding_base_path=str(tmp_path))

    def test_raises_when_partial_env_vars(self, tmp_path: Path) -> None:
        env = {"DESTINATION_CLIENT_ID": "cid"}
        with patch.dict("os.environ", env, clear=True):
            with pytest.raises(ValueError, match="DESTINATION_CLIENT_SECRET"):
                read_destination_binding("nonexistent", binding_base_path=str(tmp_path))

    def test_prefers_files_over_env_vars(self, tmp_path: Path) -> None:
        instance_dir = tmp_path / "inst"
        instance_dir.mkdir()
        (instance_dir / "clientid").write_text("file-cid")
        (instance_dir / "clientsecret").write_text("file-secret")
        (instance_dir / "url").write_text("https://file.com")
        (instance_dir / "uri").write_text("https://file-dest.com")

        env = {
            "DESTINATION_CLIENT_ID": "env-cid",
            "DESTINATION_CLIENT_SECRET": "env-secret",
            "DESTINATION_AUTH_URL": "https://env.com",
            "DESTINATION_BASE_URL": "https://env-dest.com",
        }
        with patch.dict("os.environ", env, clear=False):
            binding = read_destination_binding("inst", binding_base_path=str(tmp_path))

        assert binding.clientid == "file-cid"

    def test_falls_back_when_directory_exists_but_files_missing(
        self, tmp_path: Path
    ) -> None:
        instance_dir = tmp_path / "inst"
        instance_dir.mkdir()
        (instance_dir / "clientid").write_text("cid")

        env = {
            "DESTINATION_CLIENT_ID": "env-cid",
            "DESTINATION_CLIENT_SECRET": "env-secret",
            "DESTINATION_AUTH_URL": "https://auth.env.com",
            "DESTINATION_BASE_URL": "https://dest.env.com",
        }
        with patch.dict("os.environ", env, clear=False):
            binding = read_destination_binding("inst", binding_base_path=str(tmp_path))

        assert binding.clientid == "env-cid"


def _make_binding() -> DestinationBinding:
    return DestinationBinding(
        clientid="cid",
        clientsecret="csecret",
        url="https://auth.example.com",
        uri="https://dest.example.com",
    )


class TestResolvedMcpDestination:
    def test_is_frozen(self) -> None:
        from app.providers.mcp.destination import ResolvedMcpDestination

        dest = ResolvedMcpDestination(
            base_url="https://mcp.example.com",
            auth_token="tok123",
        )
        with pytest.raises(Exception):
            dest.base_url = "other"  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        from app.providers.mcp.destination import ResolvedMcpDestination

        with pytest.raises(Exception):
            ResolvedMcpDestination(
                base_url="https://mcp.example.com",
                auth_token="tok123",
                extra="nope",  # type: ignore[call-arg]
            )


class TestFetchDestinationServiceToken:
    def test_posts_client_credentials_and_returns_token(self) -> None:
        from app.providers.mcp.destination import fetch_destination_service_token

        binding = _make_binding()
        mock_response = type(
            "Resp",
            (),
            {
                "json": lambda self: {"access_token": "dest-tok-123"},
                "raise_for_status": lambda self: None,
            },
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.post.return_value = mock_response

            token = fetch_destination_service_token(binding)

        assert token == "dest-tok-123"
        mock_client.post.assert_called_once()
        call_kwargs = mock_client.post.call_args
        assert call_kwargs[0][0] == "https://auth.example.com/oauth/token"
        assert call_kwargs[1]["data"]["grant_type"] == "client_credentials"
        assert call_kwargs[1]["data"]["client_id"] == "cid"
        assert call_kwargs[1]["data"]["client_secret"] == "csecret"

    def test_raises_on_http_error(self) -> None:
        from app.providers.mcp.destination import fetch_destination_service_token

        binding = _make_binding()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.post.return_value.raise_for_status.side_effect = Exception(
                "401 Unauthorized"
            )

            with pytest.raises(Exception, match="401"):
                fetch_destination_service_token(binding)


class TestFetchDestinationConfig:
    def test_extracts_url_and_token_from_response(self) -> None:
        from app.providers.mcp.destination import (
            ResolvedMcpDestination,
            fetch_destination_config,
        )

        binding = _make_binding()
        api_response = {
            "authTokens": [{"value": "mcp-bearer-tok"}],
            "destinationConfiguration": {
                "URL": "https://mcp-hub.example.com/api/mcp-service/v1/mcp",
            },
        }
        mock_response = type(
            "Resp",
            (),
            {
                "is_success": True,
                "json": lambda self: api_response,
            },
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.get.return_value = mock_response

            result = fetch_destination_config("MCP_HUB", binding, "dest-tok")

        assert isinstance(result, ResolvedMcpDestination)
        assert result.base_url == "https://mcp-hub.example.com/api/mcp-service/v1/mcp"
        assert result.auth_token == "mcp-bearer-tok"
        mock_client.get.assert_called_once()
        call_args = mock_client.get.call_args
        assert "/destinations/MCP_HUB" in call_args[0][0]
        assert call_args[1]["headers"]["Authorization"] == "Bearer dest-tok"

    def test_raises_on_missing_auth_tokens(self) -> None:
        from app.providers.mcp.destination import fetch_destination_config

        binding = _make_binding()
        api_response = {
            "authTokens": [],
            "destinationConfiguration": {"URL": "https://mcp.example.com"},
        }
        mock_response = type(
            "Resp", (), {"is_success": True, "json": lambda self: api_response}
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.get.return_value = mock_response

            with pytest.raises(RuntimeError, match="No auth tokens"):
                fetch_destination_config("MCP_HUB", binding, "dest-tok")

    def test_raises_on_missing_url(self) -> None:
        from app.providers.mcp.destination import fetch_destination_config

        binding = _make_binding()
        api_response = {
            "authTokens": [{"value": "tok"}],
            "destinationConfiguration": {},
        }
        mock_response = type(
            "Resp", (), {"is_success": True, "json": lambda self: api_response}
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.get.return_value = mock_response

            with pytest.raises(RuntimeError, match="No URL found"):
                fetch_destination_config("MCP_HUB", binding, "dest-tok")

    def test_raises_on_http_failure(self) -> None:
        from app.providers.mcp.destination import fetch_destination_config

        binding = _make_binding()
        mock_response = type(
            "Resp",
            (),
            {
                "is_success": False,
                "status_code": 404,
                "text": "Not Found",
            },
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.get.return_value = mock_response

            with pytest.raises(RuntimeError, match="Failed to get destination"):
                fetch_destination_config("MCP_HUB", binding, "dest-tok")
