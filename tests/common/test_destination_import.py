from __future__ import annotations

import unittest


class TestDestinationImport(unittest.TestCase):
    def test_destination_resolver_importable_from_src(self) -> None:
        from app.common.utils.destination import DestinationResolver

        self.assertTrue(callable(getattr(DestinationResolver, "resolve", None)))

    def test_static_resolver_importable_from_src(self) -> None:
        from app.common.utils.destination import StaticDestinationResolver

        self.assertTrue(callable(StaticDestinationResolver))

    def test_resolved_destination_importable_from_src(self) -> None:
        from app.common.utils.destination import ResolvedDestination

        self.assertTrue(callable(ResolvedDestination))

    def test_destination_resolve_error_importable_from_src(self) -> None:
        from app.common.utils.destination import DestinationResolveError

        self.assertTrue(issubclass(DestinationResolveError, Exception))

    def test_transparent_proxy_resolver_importable_from_src(self) -> None:
        from app.common.utils.destination import TransparentProxyDestinationResolver

        self.assertTrue(callable(TransparentProxyDestinationResolver))


if __name__ == "__main__":
    unittest.main()
