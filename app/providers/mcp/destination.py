from __future__ import annotations

import logging
import os
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)

_REQUIRED_BINDING_FILES = ("clientid", "clientsecret", "url", "uri")

_ENV_VAR_MAP: dict[str, str] = {
    "clientid": "DESTINATION_CLIENT_ID",
    "clientsecret": "DESTINATION_CLIENT_SECRET",
    "url": "DESTINATION_AUTH_URL",
    "uri": "DESTINATION_BASE_URL",
}


class DestinationBinding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    clientid: str
    clientsecret: str
    url: str
    uri: str


def _read_from_files(binding_dir: Path) -> DestinationBinding | None:
    if not binding_dir.exists():
        return None
    if not all((binding_dir / f).exists() for f in _REQUIRED_BINDING_FILES):
        logger.warning(
            "mcp.destination.binding_incomplete",
            extra={"path": str(binding_dir)},
        )
        return None
    data = {
        field: (binding_dir / field).read_text().strip()
        for field in _REQUIRED_BINDING_FILES
    }
    logger.info(
        "mcp.destination.binding_from_files",
        extra={"path": str(binding_dir)},
    )
    return DestinationBinding(**data)


def _read_from_env() -> DestinationBinding:
    missing = [
        env_var for env_var in _ENV_VAR_MAP.values() if not os.environ.get(env_var)
    ]
    if missing:
        raise ValueError(
            "Destination credentials not found. Set environment variables: "
            + ", ".join(missing)
        )
    data = {field: os.environ[env_var] for field, env_var in _ENV_VAR_MAP.items()}
    logger.info("mcp.destination.binding_from_env")
    return DestinationBinding(**data)


def read_destination_binding(
    instance_name: str,
    binding_base_path: str = "/etc/secrets/appfnd/destination",
) -> DestinationBinding:
    binding_dir = Path(binding_base_path) / instance_name
    from_files = _read_from_files(binding_dir)
    if from_files is not None:
        return from_files
    return _read_from_env()


class ResolvedMcpDestination(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str
    auth_token: str


def fetch_destination_service_token(binding: DestinationBinding) -> str:

    token_url = f"{binding.url}/oauth/token"
    with httpx.Client() as client:
        response = client.post(
            token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "client_credentials",
                "client_id": binding.clientid,
                "client_secret": binding.clientsecret,
            },
        )
        response.raise_for_status()
        payload = response.json()
        access_token = payload.get("access_token")
        if not access_token:
            payload_keys = list(payload.keys()) if isinstance(payload, dict) else []
            logger.warning(
                "mcp.destination.oauth_missing_access_token",
                extra={"payload_keys": payload_keys},
            )
            raise RuntimeError("OAuth response missing 'access_token'")
        logger.info("mcp.destination.token_obtained")
        return access_token


def fetch_destination_config(
    destination_name: str,
    binding: DestinationBinding,
    dest_token: str,
) -> ResolvedMcpDestination:

    destination_url = (
        f"{binding.uri}/destination-configuration/v1/destinations/{destination_name}"
    )
    with httpx.Client() as client:
        response = client.get(
            destination_url,
            headers={"Authorization": f"Bearer {dest_token}"},
        )

    if not response.is_success:
        logger.warning(
            "mcp.destination.fetch_failed",
            extra={
                "destination": destination_name,
                "status_code": response.status_code,
                "response_length": len(response.text or ""),
            },
        )
        raise RuntimeError(
            f"Failed to get destination '{destination_name}': "
            f"HTTP {response.status_code}"
        )

    dest_config = response.json()

    auth_tokens = dest_config.get("authTokens", [])
    if not auth_tokens:
        raise RuntimeError(f"No auth tokens found in destination '{destination_name}'")

    dest_props = dest_config.get("destinationConfiguration", {})
    base_url = dest_props.get("URL")
    if not base_url:
        raise RuntimeError(f"No URL found in destination '{destination_name}'")

    logger.info(
        "mcp.destination.config_fetched",
        extra={"destination": destination_name},
    )
    return ResolvedMcpDestination(
        base_url=base_url,
        auth_token=auth_tokens[0]["value"],
    )
