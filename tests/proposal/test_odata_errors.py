from __future__ import annotations

import unittest


from app.providers.odata.errors import ODataFetchError


class ODataFetchErrorTests(unittest.TestCase):
    def test_is_exception_subclass(self) -> None:
        self.assertTrue(issubclass(ODataFetchError, Exception))

    def test_stores_message(self) -> None:
        err = ODataFetchError("unsupported case: unknown")
        self.assertEqual(str(err), "unsupported case: unknown")

    def test_stores_http_status_code(self) -> None:
        err = ODataFetchError("server error", http_status=500)
        self.assertEqual(err.http_status, 500)

    def test_http_status_defaults_to_none(self) -> None:
        err = ODataFetchError("some error")
        self.assertIsNone(err.http_status)


if __name__ == "__main__":
    unittest.main()
