from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.common.utils.destination import (
    DestinationResolveError,
    ResolvedDestination,
    StaticDestinationResolver,
)
from app.changer.backend import ChangerBackend
from app.changer.utils.odata_backend import ODataChangerBackend
from app.providers.odata.errors import ODataFetchError


@pytest.fixture
def resolver() -> StaticDestinationResolver:
    return StaticDestinationResolver(
        url="http://proxy.local",
        headers={"X-Destination-Name": "ER1_001"},
    )


@pytest.fixture
def backend(resolver: StaticDestinationResolver) -> ODataChangerBackend:
    return ODataChangerBackend(destination_resolver=resolver)


def _make_v4_response(results: list[dict[str, object]]) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"value": results}
    return response


def _make_v2_response(results: list[dict[str, object]]) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"d": {"results": results}}
    return response


def _make_error_response(
    status_code: int, error_message: str = "Something went wrong"
) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = f'{{"error":{{"message":{{"value":"{error_message}"}}}}}}'
    response.json.return_value = {"error": {"message": {"value": error_message}}}
    return response


def _make_dual_mock_client(v4_response: MagicMock, v2_response: MagicMock) -> AsyncMock:
    """Create a mock client that dispatches based on URL (v4 vs v2)."""
    mock_client = AsyncMock()

    async def _dispatch_get(url: str, **kwargs: object) -> MagicMock:
        if "C_FinTransactionManage" in url:
            return v2_response
        return v4_response

    mock_client.get.side_effect = _dispatch_get
    return mock_client


class TestODataChangerBackendProtocol:
    def test_implements_changer_backend(self, backend: ODataChangerBackend) -> None:
        assert isinstance(backend, ChangerBackend)

    def test_constructor_accepts_destination_resolver(self) -> None:
        resolver = StaticDestinationResolver(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataChangerBackend(destination_resolver=resolver)
        assert backend._resolver is resolver


class TestFetchInstrumentDetailsSuccess:
    @pytest.mark.asyncio
    async def test_success_returns_merged_instruments(
        self, backend: ODataChangerBackend
    ) -> None:
        v4_raw = {
            "CompanyCode": "1000",
            "FinancialTransaction": "FT-001",
            "_MainFlow": [{"FinTransFlowType": "2000"}],
        }
        v2_raw = {
            "CompanyCode": "1000",
            "FinancialTransaction": "FT-001",
            "Counterparty": "BP-100",
            "AmountInTransactionCurrency": "500000.00",
            "TermStartDate": "/Date(1672531200000)/",
            "TermEndDate": "/Date(1704067200000)/",
            "ConditionPercentageRate": "3.50",
            "FinTransFlowNomAmtCrcy": "EUR",
        }
        mock_client = _make_dual_mock_client(
            _make_v4_response([v4_raw]), _make_v2_response([v2_raw])
        )

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        assert len(result) == 1
        assert result[0]["company_code"] == "1000"
        assert result[0]["transaction_number"] == "FT-001"
        assert result[0]["main_flow_type"] == "2000"
        assert result[0]["counterparty"] == "BP-100"
        assert result[0]["payment_amount"] == "500000.00"

    @pytest.mark.asyncio
    async def test_both_endpoints_are_called(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        assert mock_client.get.call_count == 2
        urls = [call.args[0] for call in mock_client.get.call_args_list]
        assert any("InterestRateInstrument" in u for u in urls)
        assert any("C_FinTransactionManage" in u for u in urls)

    @pytest.mark.asyncio
    async def test_defaults_key_date_to_today(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with (
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
            patch("app.changer.utils.odata_backend.date") as mock_date,
        ):
            mock_date.today.return_value.isoformat.return_value = "2026-04-11"
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
            )

        v2_url = next(
            call.args[0]
            for call in mock_client.get.call_args_list
            if "C_FinTransactionManage" in call.args[0]
        )
        assert "2026-04-11" in v2_url


class TestFetchInstrumentDetailsApiError:
    @pytest.mark.asyncio
    async def test_v4_non_200_raises_odata_fetch_error(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_error = _make_error_response(500, "Internal Server Error")
        mock_v2_ok = _make_v2_response([])

        async def _dispatch(url: str, **kwargs: object) -> MagicMock:
            if "C_FinTransactionManage" in url:
                return mock_v2_ok
            return mock_error

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.side_effect = _dispatch
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with pytest.raises(ODataFetchError) as exc_info:
                await backend.fetch_instrument_details(
                    company_code="1000",
                    financial_transaction="FT-001",
                    key_date="2026-04-11",
                )

        assert exc_info.value.http_status == 500
        assert "Internal Server Error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_v2_non_200_raises_odata_fetch_error(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_v4_ok = _make_v4_response([])
        mock_error = _make_error_response(500, "V2 Server Error")

        async def _dispatch(url: str, **kwargs: object) -> MagicMock:
            if "C_FinTransactionManage" in url:
                return mock_error
            return mock_v4_ok

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.side_effect = _dispatch
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with pytest.raises(ODataFetchError) as exc_info:
                await backend.fetch_instrument_details(
                    company_code="1000",
                    financial_transaction="FT-001",
                    key_date="2026-04-11",
                )

        assert "V2 Server Error" in str(exc_info.value)


class TestFetchInstrumentDetailsHeaders:
    @pytest.mark.asyncio
    async def test_v4_call_uses_odata_v4_accept_header(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        v4_call = next(
            c
            for c in mock_client.get.call_args_list
            if "InterestRateInstrument" in c.args[0]
        )
        assert (
            v4_call.kwargs["headers"]["Accept"]
            == "application/json;odata.metadata=minimal"
        )

    @pytest.mark.asyncio
    async def test_v2_call_uses_odata_v2_accept_header(
        self, backend: ODataChangerBackend
    ) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        v2_call = next(
            c
            for c in mock_client.get.call_args_list
            if "C_FinTransactionManage" in c.args[0]
        )
        assert v2_call.kwargs["headers"]["Accept"] == "application/json"

    @pytest.mark.asyncio
    async def test_uses_correct_destination_name(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={"X-Destination-Name": "ER1_001"},
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        mock_resolver.resolve.assert_called_once_with("ER1_001")


class TestFetchInstrumentDetailsDestinationNameFromEnv:
    @pytest.mark.asyncio
    async def test_uses_env_destination_name_when_set(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with (
            patch.dict("os.environ", {"ODATA_DESTINATION": "cc3-708-trm"}),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        mock_resolver.resolve.assert_called_once_with("cc3-708-trm")

    @pytest.mark.asyncio
    async def test_defaults_to_er1_001_when_env_not_set(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        mock_resolver.resolve.assert_called_once_with("ER1_001")


class TestChangeInstrumentDestinationNameFromEnv:
    @pytest.mark.asyncio
    async def test_change_uses_env_destination_name(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with (
            patch.dict("os.environ", {"ODATA_DESTINATION": "cc3-708-trm"}),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        mock_resolver.resolve.assert_called_with("cc3-708-trm")


class TestFetchInstrumentDetailsDestinationError:
    @pytest.mark.asyncio
    async def test_destination_error_raises_odata_fetch_error(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.side_effect = DestinationResolveError(
            "destination 'ER1_001' not found"
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)

        with pytest.raises(ODataFetchError, match="destination error"):
            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )


class TestFetchInstrumentDetailsSslSkip:
    @pytest.mark.asyncio
    async def test_skip_ssl_when_env_set(self, backend: ODataChangerBackend) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with (
            patch.dict("os.environ", {"SAP_ODATA_SKIP_SSL": "true"}),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        for call in mock_cls.call_args_list:
            assert call.kwargs.get("verify") is False

    @pytest.mark.asyncio
    async def test_ssl_verified_by_default(self, backend: ODataChangerBackend) -> None:
        mock_client = _make_dual_mock_client(
            _make_v4_response([]), _make_v2_response([])
        )

        with (
            patch.dict("os.environ", {}, clear=False),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_instrument_details(
                company_code="1000",
                financial_transaction="FT-001",
                key_date="2026-04-11",
            )

        for call in mock_cls.call_args_list:
            assert "verify" not in call.kwargs


def _make_csrf_response(
    token: str = "abc-csrf-token-123",
    cookies: tuple[str, ...] = ("sap-session=xyz",),
) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"x-csrf-token", token.encode()),
    ]
    for c in cookies:
        raw_headers.append((b"set-cookie", c.encode()))
    response.headers = httpx.Headers(raw_headers)
    return response


def _make_post_success_response(status_code: int = 201) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = {
        "FinTransFlowType": "2100",
        "FinTransFlowPaymentDate": "2026-06-15",
        "FinTransFlowPaytAmt": "500000.00",
        "FinTransFlowPaytAmtCrcy": "EUR",
    }
    return response


def _make_post_error_response(
    status_code: int = 400, error_message: str = "Bad Request"
) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = f'{{"error":{{"message":{{"value":"{error_message}"}}}}}}'
    response.json.return_value = {"error": {"message": {"value": error_message}}}
    return response


_CHANGE_KWARGS: dict[str, str] = {
    "case": "amount_increase",
    "company_code": "1000",
    "financial_transaction": "FT-001",
    "flow_type": "2100",
    "increase_amount": "500000.00",
    "currency_code": "EUR",
    "payment_date": "2026-06-15",
}


class TestChangeInstrumentCsrfFetch:
    @pytest.mark.asyncio
    async def test_csrf_get_uses_top_zero(self, backend: ODataChangerBackend) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        get_url = mock_client.get.call_args.args[0]
        assert "$top=0" in get_url

    @pytest.mark.asyncio
    async def test_csrf_get_sends_fetch_header(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        get_headers = mock_client.get.call_args.kwargs.get("headers", {})
        assert get_headers.get("x-csrf-token") == "fetch"


class TestChangeInstrumentPostRequest:
    @pytest.mark.asyncio
    async def test_post_url_contains_main_flow_path(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_url = mock_client.post.call_args.args[0]
        assert "/_MainFlow" in post_url
        assert "/1000/FT-001/_MainFlow" in post_url

    @pytest.mark.asyncio
    async def test_post_sends_csrf_token(self, backend: ODataChangerBackend) -> None:
        csrf_resp = _make_csrf_response("my-token-42")
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_headers = mock_client.post.call_args.kwargs.get("headers", {})
        assert post_headers.get("x-csrf-token") == "my-token-42"

    @pytest.mark.asyncio
    async def test_post_sends_cookie(self, backend: ODataChangerBackend) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_headers = mock_client.post.call_args.kwargs.get("headers", {})
        assert post_headers.get("cookie") == "sap-session=xyz"

    @pytest.mark.asyncio
    async def test_post_joins_multiple_cookies(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response(
            cookies=(
                "sap-contextid=abc",
                "SAP_SESSIONID_ER1=def",
                "sap-usercontext=ghi",
            ),
        )
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_headers = mock_client.post.call_args.kwargs.get("headers", {})
        cookie_value = post_headers.get("cookie", "")
        assert "sap-contextid=abc" in cookie_value
        assert "SAP_SESSIONID_ER1=def" in cookie_value
        assert "sap-usercontext=ghi" in cookie_value

    @pytest.mark.asyncio
    async def test_post_sends_json_content_type(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_headers = mock_client.post.call_args.kwargs.get("headers", {})
        assert post_headers.get("Content-Type") == "application/json"

    @pytest.mark.asyncio
    async def test_post_body_contains_flow_type(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        post_json = mock_client.post.call_args.kwargs.get("json", {})
        assert post_json["FinTransFlowType"] == "2100"


class TestChangeInstrumentSuccess:
    @pytest.mark.asyncio
    async def test_returns_result_dict_on_201(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response(201)

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await backend.change_amount_increase(**_CHANGE_KWARGS)

        assert isinstance(result, dict)
        assert result["FinTransFlowType"] == "2100"


class TestChangeInstrumentError:
    @pytest.mark.asyncio
    async def test_non_201_raises_odata_change_error(
        self, backend: ODataChangerBackend
    ) -> None:
        from app.providers.odata.errors import ODataChangeError

        csrf_resp = _make_csrf_response()
        post_resp = _make_post_error_response(400, "Invalid data")

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with pytest.raises(ODataChangeError) as exc_info:
                await backend.change_amount_increase(**_CHANGE_KWARGS)

        assert exc_info.value.http_status == 400
        assert "Invalid data" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_destination_error_raises_odata_change_error(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        mock_resolver = MagicMock()
        mock_resolver.resolve.side_effect = DestinationResolveError(
            "destination 'ER1_001' not found"
        )
        backend = ODataChangerBackend(destination_resolver=mock_resolver)

        with pytest.raises(ODataChangeError, match="destination error"):
            await backend.change_amount_increase(**_CHANGE_KWARGS)


class TestChangeInstrumentSslSkip:
    @pytest.mark.asyncio
    async def test_skip_ssl_when_env_set(self, backend: ODataChangerBackend) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with (
            patch.dict("os.environ", {"SAP_ODATA_SKIP_SSL": "true"}),
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_increase(**_CHANGE_KWARGS)

        mock_cls.assert_called_once_with(verify=False)


def _make_resolver() -> StaticDestinationResolver:
    return StaticDestinationResolver(
        url="http://proxy.local",
        headers={"X-Destination-Name": "ER1_001"},
    )


MockType = MagicMock


class TestODataChangerBackendTerminateInstrument:
    @pytest.mark.asyncio
    async def test_raises_change_error_on_non_200(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        mock_csrf = _make_csrf_response()
        mock_error_response = MagicMock()
        mock_error_response.status_code = 400
        mock_error_response.text = "Bad Request"
        mock_error_response.json.return_value = {
            "error": {"message": {"value": "Bad Request"}}
        }
        mock_error_response.elapsed = None
        mock_error_response.headers = {}

        backend = ODataChangerBackend(destination_resolver=_make_resolver())
        with (
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_csrf
            mock_client.post.return_value = mock_error_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with pytest.raises(ODataChangeError):
                await backend.terminate_instrument(
                    case="premature",
                    company_code="1000",
                    financial_transaction="FT-001",
                    termination_date="2026-06-15",
                )

    @pytest.mark.asyncio
    async def test_returns_response_json_on_success(self) -> None:
        mock_post_response = MagicMock()
        mock_post_response.status_code = 200
        mock_post_response.elapsed = None
        mock_post_response.headers = {}
        mock_post_response.json.return_value = {
            "status": "200",
            "message": "Instrument terminated",
        }

        backend = ODataChangerBackend(destination_resolver=_make_resolver())
        with (
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = _make_csrf_response()
            mock_client.post.return_value = mock_post_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await backend.terminate_instrument(
                case="premature",
                company_code="1000",
                financial_transaction="FT-001",
                termination_date="2026-06-15",
            )
        assert result["status"] == "200"

    @pytest.mark.asyncio
    async def test_posts_to_terminate_instrument_path(self) -> None:
        mock_post_response = MagicMock()
        mock_post_response.status_code = 200
        mock_post_response.elapsed = None
        mock_post_response.headers = {}
        mock_post_response.json.return_value = {}

        backend = ODataChangerBackend(destination_resolver=_make_resolver())
        with (
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = _make_csrf_response()
            mock_client.post.return_value = mock_post_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.terminate_instrument(
                case="premature",
                company_code="1000",
                financial_transaction="FT-001",
                termination_date="2026-06-15",
            )
        post_url = mock_client.post.call_args.args[0]
        assert "SAP__self.Terminate" in post_url
        assert "1000" in post_url
        assert "FT-001" in post_url

    @pytest.mark.asyncio
    async def test_terminate_body_contains_termination_fields(self) -> None:
        mock_post_response = MagicMock()
        mock_post_response.status_code = 200
        mock_post_response.elapsed = None
        mock_post_response.headers = {}
        mock_post_response.json.return_value = {}

        backend = ODataChangerBackend(destination_resolver=_make_resolver())
        with (
            patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = _make_csrf_response()
            mock_client.post.return_value = mock_post_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.terminate_instrument(
                case="premature",
                company_code="1000",
                financial_transaction="FT-001",
                termination_date="2026-06-15",
            )
        post_body = mock_client.post.call_args.kwargs.get("json", {})
        assert "FinTransactionTerminationDate" in post_body
        assert post_body["FinTransactionTerminationDate"] == "2026-06-15"


def _add_elapsed(mock_response: MagicMock, seconds: float = 0.25) -> MagicMock:
    mock_response.elapsed = MagicMock()
    mock_response.elapsed.total_seconds.return_value = seconds
    if not hasattr(mock_response, "text") or not isinstance(mock_response.text, str):
        mock_response.text = "{}"
    if not hasattr(mock_response, "headers") or not isinstance(
        mock_response.headers, (dict, httpx.Headers)
    ):
        mock_response.headers = {"content-type": "application/json"}
    return mock_response


class TestFetchInstrumentDetailsHttpLogging:
    @pytest.mark.asyncio
    async def test_logs_request_and_response(
        self, backend: ODataChangerBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        mock_v4 = _add_elapsed(_make_v4_response([]))
        mock_v2 = _add_elapsed(_make_v2_response([]))
        mock_client = _make_dual_mock_client(mock_v4, mock_v2)

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(
                logging.DEBUG, logger="app.changer.utils.odata_backend"
            ):
                await backend.fetch_instrument_details(
                    company_code="1000",
                    financial_transaction="FT-001",
                    key_date="2026-04-11",
                )

        req_logs = [r for r in caplog.records if r.message == "odata.http_request"]
        assert len(req_logs) == 2, "expected 2 request logs (v4 GET + v2 GET)"

        resp_logs = [r for r in caplog.records if r.message == "odata.http_response"]
        assert len(resp_logs) == 2, "expected 2 response logs (v4 + v2)"

    @pytest.mark.asyncio
    async def test_logs_response_on_error(
        self, backend: ODataChangerBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        mock_v4_error = _add_elapsed(_make_error_response(500, "Server Error"), 1.5)
        mock_v2 = _add_elapsed(_make_v2_response([]))

        async def _dispatch(url: str, **kwargs: object) -> MagicMock:
            if "C_FinTransactionManage" in url:
                return mock_v2
            return mock_v4_error

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.side_effect = _dispatch
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(
                logging.DEBUG, logger="app.changer.utils.odata_backend"
            ):
                with pytest.raises(ODataFetchError):
                    await backend.fetch_instrument_details(
                        company_code="1000",
                        financial_transaction="FT-001",
                        key_date="2026-04-11",
                    )

        resp_logs = [r for r in caplog.records if r.message == "odata.http_response"]
        assert len(resp_logs) >= 1, "expected at least 1 response log on error"


class TestChangeInstrumentHttpLogging:
    @pytest.mark.asyncio
    async def test_logs_csrf_request_and_response(
        self, backend: ODataChangerBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        csrf_resp = _add_elapsed(_make_csrf_response(), 0.1)
        post_resp = _add_elapsed(_make_post_success_response(), 0.5)

        with patch("app.changer.utils.odata_csrf.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(logging.DEBUG, logger="app.changer.utils.odata_csrf"):
                await backend.change_amount_increase(**_CHANGE_KWARGS)

        req_logs = [r for r in caplog.records if r.message == "odata.http_request"]
        assert len(req_logs) == 2, "expected 2 request logs (csrf GET + POST)"
        assert req_logs[0].method == "GET"  # type: ignore[attr-defined]
        assert req_logs[1].method == "POST"  # type: ignore[attr-defined]

        resp_logs = [r for r in caplog.records if r.message == "odata.http_response"]
        assert len(resp_logs) == 2, "expected 2 response logs (csrf + post)"

    @pytest.mark.asyncio
    async def test_logs_post_response_on_error(
        self, backend: ODataChangerBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        from app.providers.odata.errors import ODataChangeError

        csrf_resp = _add_elapsed(_make_csrf_response(), 0.1)
        post_resp = _add_elapsed(_make_post_error_response(400, "Bad Request"), 0.3)

        with patch("app.changer.utils.odata_csrf.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(logging.DEBUG, logger="app.changer.utils.odata_csrf"):
                with pytest.raises(ODataChangeError):
                    await backend.change_amount_increase(**_CHANGE_KWARGS)

        resp_logs = [r for r in caplog.records if r.message == "odata.http_response"]
        assert len(resp_logs) == 2, "expected 2 response logs even on post error"
        assert resp_logs[1].status_code == 400  # type: ignore[attr-defined]


_DECREASE_KWARGS: dict[str, str] = {
    "case": "premature",
    "company_code": "1000",
    "financial_transaction": "FT-001",
    "flow_type": "2100",
    "decrease_amount": "150000.00",
    "currency_code": "EUR",
    "payment_date": "2026-06-15",
}


class TestChangeAmountDecrease:
    """Phase D — H10 regression.

    Before this phase, ``change_amount_decrease`` passed
    ``decrease_amount`` to a parameter literally named ``increase_amount``
    on ``build_change_main_flow_body``. The runtime value was correct
    but the parameter name was misleading and there was zero coverage
    for the decrease path. After Phase D the body builder uses
    ``payt_amt`` and these tests pin that the decrease path emits the
    user-supplied amount as ``FinTransFlowPaytAmt``.
    """

    @pytest.mark.asyncio
    async def test_post_body_carries_user_supplied_decrease_amount(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_decrease(**_DECREASE_KWARGS)

        post_body = mock_client.post.call_args.kwargs["json"]
        assert post_body["FinTransFlowPaytAmt"] == 150000.00
        assert post_body["FinTransFlowPaytAmtCrcy"] == "EUR"
        assert post_body["FinTransFlowType"] == "2100"
        assert post_body["FinTransFlowPaymentDate"] == "2026-06-15"

    @pytest.mark.asyncio
    async def test_post_url_targets_main_flow_path(
        self, backend: ODataChangerBackend
    ) -> None:
        csrf_resp = _make_csrf_response()
        post_resp = _make_post_success_response()

        with patch("app.changer.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = csrf_resp
            mock_client.post.return_value = post_resp
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.change_amount_decrease(**_DECREASE_KWARGS)

        post_url = mock_client.post.call_args.args[0]
        assert "_MainFlow" in post_url
        assert "1000" in post_url
        assert "FT-001" in post_url
