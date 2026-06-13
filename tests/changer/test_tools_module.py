from __future__ import annotations

import unittest


class ChangerToolsModuleTests(unittest.TestCase):
    def test_fetch_instrument_details_importable_from_tools_package(self) -> None:
        from app.changer.tools import create_fetch_instrument_details_tool

        self.assertTrue(callable(create_fetch_instrument_details_tool))

    def test_fetch_instrument_details_importable_from_individual_module(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        self.assertTrue(callable(create_fetch_instrument_details_tool))

    def test_change_amount_increase_importable_from_tools_package(self) -> None:
        from app.changer.tools import create_change_amount_increase_tool

        self.assertTrue(callable(create_change_amount_increase_tool))

    def test_change_amount_increase_importable_from_individual_module(self) -> None:
        from app.changer.tools.change_amount_increase_tool import (
            create_change_amount_increase_tool,
        )

        self.assertTrue(callable(create_change_amount_increase_tool))


if __name__ == "__main__":
    unittest.main()
