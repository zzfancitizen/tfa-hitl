from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from sap_cloud_sdk.destination import (
    AccessStrategy,
    ClientCreationError,
    ConfigError,
    Destination,
    DestinationClient,
    DestinationNotFoundError,
    HttpError,
    TransparentProxyDestination,
    create_client,
)


class DestinationResolveError(Exception):
    pass


class ResolvedDestination(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str
    headers: dict[str, str]


@runtime_checkable
class DestinationResolver(Protocol):
    def resolve(self, name: str) -> ResolvedDestination: ...


class StaticDestinationResolver:
    def __init__(self, *, url: str, headers: dict[str, str]) -> None:
        self._url = url
        self._headers = headers

    def resolve(self, name: str) -> ResolvedDestination:
        return ResolvedDestination(url=self._url, headers=self._headers)


class TransparentProxyDestinationResolver:
    def __init__(self, *, proxy_url: str) -> None:
        self._proxy_url = proxy_url

    def resolve(self, name: str) -> ResolvedDestination:
        return ResolvedDestination(
            url=self._proxy_url,
            headers={"X-Destination-Name": name},
        )


class BtpDestinationResolver:
    def __init__(self, *, instance: str) -> None:
        self._instance = instance
        self._client: DestinationClient | None = None

    def _get_client(self) -> DestinationClient:
        if self._client is None:
            try:
                self._client = create_client(
                    instance=self._instance,
                    use_default_proxy=True,
                )
            except (ClientCreationError, ConfigError) as exc:
                raise DestinationResolveError(str(exc)) from exc
        return self._client

    def resolve(self, name: str) -> ResolvedDestination:
        client = self._get_client()
        try:
            dest = client.get_subaccount_destination(
                name,
                access_strategy=AccessStrategy.PROVIDER_ONLY,
            )
        except (DestinationNotFoundError, HttpError, ConfigError) as exc:
            raise DestinationResolveError(str(exc)) from exc

        if dest is None:
            raise DestinationResolveError(
                f"destination '{name}' not found: SDK returned None"
            )

        if isinstance(dest, TransparentProxyDestination):
            return ResolvedDestination(
                url=str(dest.url),
                headers=dict(dest.headers),
            )

        if isinstance(dest, Destination):
            headers: dict[str, str] = {}
            for token in dest.auth_tokens:
                headers.update(token.http_header)
            return ResolvedDestination(
                url=str(dest.url),
                headers=headers,
            )

        raise DestinationResolveError(
            f"unexpected destination type: {type(dest).__name__}"
        )
