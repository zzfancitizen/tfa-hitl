from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.common.utils.destination import (
    BtpDestinationResolver,
    DestinationResolveError,
    DestinationResolver,
    ResolvedDestination,
    StaticDestinationResolver,
    TransparentProxyDestinationResolver,
)


class TestResolvedDestination:
    def test_is_frozen(self) -> None:
        dest = ResolvedDestination(
            url="http://proxy.local",
            headers={"X-Destination-Name": "TEST"},
        )
        with pytest.raises(Exception):
            dest.url = "http://other"  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(Exception):
            ResolvedDestination(
                url="http://proxy.local",
                headers={},
                extra_field="nope",  # type: ignore[call-arg]
            )


class TestStaticDestinationResolver:
    def test_implements_protocol(self) -> None:
        resolver = StaticDestinationResolver(
            url="http://proxy.local",
            headers={"X-Destination-Name": "TEST"},
        )
        assert isinstance(resolver, DestinationResolver)

    def test_returns_configured_url_and_headers(self) -> None:
        resolver = StaticDestinationResolver(
            url="http://proxy.local",
            headers={"X-Destination-Name": "ER1_001"},
        )
        result = resolver.resolve("ER1_001")
        assert result.url == "http://proxy.local"
        assert result.headers == {"X-Destination-Name": "ER1_001"}


class TestTransparentProxyDestinationResolver:
    def test_implements_protocol(self) -> None:
        resolver = TransparentProxyDestinationResolver(
            proxy_url="http://appfnd-destination-proxy.app-fnd-managed",
        )
        assert isinstance(resolver, DestinationResolver)

    def test_returns_proxy_url_with_destination_header(self) -> None:
        resolver = TransparentProxyDestinationResolver(
            proxy_url="http://appfnd-destination-proxy.app-fnd-managed",
        )
        result = resolver.resolve("ER1_001")
        assert result.url == "http://appfnd-destination-proxy.app-fnd-managed"
        assert result.headers == {"X-Destination-Name": "ER1_001"}

    def test_destination_name_forwarded_from_argument(self) -> None:
        resolver = TransparentProxyDestinationResolver(
            proxy_url="http://proxy.local",
        )
        result = resolver.resolve("OTHER_DEST")
        assert result.headers == {"X-Destination-Name": "OTHER_DEST"}

    def test_proxy_url_stable_across_calls(self) -> None:
        resolver = TransparentProxyDestinationResolver(
            proxy_url="http://proxy.local",
        )
        r1 = resolver.resolve("DEST_A")
        r2 = resolver.resolve("DEST_B")
        assert r1.url == r2.url == "http://proxy.local"
        assert r1.headers["X-Destination-Name"] == "DEST_A"
        assert r2.headers["X-Destination-Name"] == "DEST_B"


class TestBtpDestinationResolver:
    def test_implements_protocol(self) -> None:
        resolver = BtpDestinationResolver(instance="my-instance")
        assert isinstance(resolver, DestinationResolver)

    def test_caches_client(self) -> None:
        from sap_cloud_sdk.destination import TransparentProxyDestination

        mock_client = MagicMock()
        mock_dest = MagicMock(spec=TransparentProxyDestination)
        mock_dest.url = "http://connectivity-proxy.ns"
        mock_dest.headers = {"X-destination-name": "ER1_001"}
        mock_client.get_subaccount_destination.return_value = mock_dest

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ) as mock_create:
            resolver = BtpDestinationResolver(instance="my-instance")
            resolver.resolve("ER1_001")
            resolver.resolve("ER1_001")

        mock_create.assert_called_once_with(
            instance="my-instance",
            use_default_proxy=True,
        )

    def test_handles_proxy_return(self) -> None:
        from sap_cloud_sdk.destination import TransparentProxyDestination

        mock_client = MagicMock()
        proxy_dest = MagicMock(spec=TransparentProxyDestination)
        proxy_dest.url = "http://connectivity-proxy.ns"
        proxy_dest.headers = {
            "X-destination-name": "ER1_001",
            "SAP-Connectivity-SCC-Location_ID": "",
        }
        mock_client.get_subaccount_destination.return_value = proxy_dest

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            result = resolver.resolve("ER1_001")

        assert result.url == "http://connectivity-proxy.ns"
        assert result.headers == {
            "X-destination-name": "ER1_001",
            "SAP-Connectivity-SCC-Location_ID": "",
        }

    def test_handles_destination_return(self) -> None:
        from sap_cloud_sdk.destination import AuthToken, Destination

        mock_client = MagicMock()
        dest = MagicMock(spec=Destination)
        dest.url = "https://er1-001.example.sap.com"
        token = MagicMock(spec=AuthToken)
        token.http_header = {"Authorization": "Bearer abc123"}
        dest.auth_tokens = [token]
        mock_client.get_subaccount_destination.return_value = dest

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            result = resolver.resolve("ER1_001")

        assert result.url == "https://er1-001.example.sap.com"
        assert result.headers == {"Authorization": "Bearer abc123"}

    def test_handles_destination_multiple_tokens(self) -> None:
        from sap_cloud_sdk.destination import AuthToken, Destination

        mock_client = MagicMock()
        dest = MagicMock(spec=Destination)
        dest.url = "https://er1-001.example.sap.com"
        token_a = MagicMock(spec=AuthToken)
        token_a.http_header = {"Authorization": "Bearer abc"}
        token_b = MagicMock(spec=AuthToken)
        token_b.http_header = {"X-Custom": "value"}
        dest.auth_tokens = [token_a, token_b]
        mock_client.get_subaccount_destination.return_value = dest

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            result = resolver.resolve("ER1_001")

        assert result.url == "https://er1-001.example.sap.com"
        assert result.headers == {"Authorization": "Bearer abc", "X-Custom": "value"}

    def test_handles_destination_no_tokens(self) -> None:
        from sap_cloud_sdk.destination import Destination

        mock_client = MagicMock()
        dest = MagicMock(spec=Destination)
        dest.url = "https://er1-001.example.sap.com"
        dest.auth_tokens = []
        mock_client.get_subaccount_destination.return_value = dest

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            result = resolver.resolve("ER1_001")

        assert result.url == "https://er1-001.example.sap.com"
        assert result.headers == {}

    def test_raises_on_none(self) -> None:
        mock_client = MagicMock()
        mock_client.get_subaccount_destination.return_value = None

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            with pytest.raises(DestinationResolveError, match="not found"):
                resolver.resolve("MISSING_DEST")

    def test_wraps_sdk_not_found(self) -> None:
        from sap_cloud_sdk.destination import DestinationNotFoundError

        mock_client = MagicMock()
        mock_client.get_subaccount_destination.side_effect = DestinationNotFoundError(
            "destination 'X' not found"
        )

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            with pytest.raises(DestinationResolveError, match="not found"):
                resolver.resolve("X")

    def test_wraps_sdk_client_creation_error_on_first_resolve(self) -> None:
        from sap_cloud_sdk.destination import ClientCreationError

        with patch(
            "app.common.utils.destination.create_client",
            side_effect=ClientCreationError("no binding"),
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            with pytest.raises(DestinationResolveError, match="no binding"):
                resolver.resolve("ER1_001")

    def test_wraps_sdk_http_error(self) -> None:
        from sap_cloud_sdk.destination import HttpError

        mock_client = MagicMock()
        mock_client.get_subaccount_destination.side_effect = HttpError(
            "502 Bad Gateway", status_code=502
        )

        with patch(
            "app.common.utils.destination.create_client",
            return_value=mock_client,
        ):
            resolver = BtpDestinationResolver(instance="my-instance")
            with pytest.raises(DestinationResolveError, match="502 Bad Gateway"):
                resolver.resolve("ER1_001")
