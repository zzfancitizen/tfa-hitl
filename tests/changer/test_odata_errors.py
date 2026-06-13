from __future__ import annotations


class TestODataFetchError:
    def test_message_preserved(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("connection refused")
        assert str(err) == "connection refused"

    def test_http_status_stored(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("not found", http_status=404)
        assert err.http_status == 404

    def test_http_status_defaults_to_none(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        err = ODataFetchError("oops")
        assert err.http_status is None

    def test_inherits_exception(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        assert issubclass(ODataFetchError, Exception)


class TestODataChangeError:
    def test_message_preserved(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("post failed")
        assert str(err) == "post failed"

    def test_http_status_stored(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("conflict", http_status=409)
        assert err.http_status == 409

    def test_http_status_defaults_to_none(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        err = ODataChangeError("oops")
        assert err.http_status is None

    def test_inherits_exception(self) -> None:
        from app.providers.odata.errors import ODataChangeError

        assert issubclass(ODataChangeError, Exception)

    def test_distinct_from_fetch_error(self) -> None:
        from app.providers.odata.errors import ODataChangeError, ODataFetchError

        assert ODataChangeError is not ODataFetchError
        change_err = ODataChangeError("x")
        assert not isinstance(change_err, ODataFetchError)
