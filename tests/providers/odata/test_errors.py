from __future__ import annotations


class TestODataFetchError:
    def test_inherits_exception(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        assert issubclass(ODataFetchError, Exception)

    def test_stores_message(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("connection refused")
        assert str(err) == "connection refused"

    def test_stores_http_status(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("server error", http_status=500)
        assert err.http_status == 500

    def test_http_status_defaults_to_none(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("oops")
        assert err.http_status is None


class TestODataChangeError:
    def test_inherits_exception(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        assert issubclass(ODataChangeError, Exception)

    def test_stores_message(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("post failed")
        assert str(err) == "post failed"

    def test_stores_http_status(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("conflict", http_status=409)
        assert err.http_status == 409

    def test_http_status_defaults_to_none(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("oops")
        assert err.http_status is None

    def test_distinct_from_fetch_error(self) -> None:
        from app.providers.odata.errors import ODataChangeError, ODataFetchError

        assert ODataChangeError is not ODataFetchError
        assert not isinstance(ODataChangeError("x"), ODataFetchError)
