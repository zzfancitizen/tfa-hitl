from __future__ import annotations

import unittest


class TestODataImport(unittest.TestCase):
    def test_odata_request_importable_from_src(self) -> None:
        from app.proposal.utils.odata import ODataRequest

        self.assertTrue(callable(ODataRequest))

    def test_build_premature_path_importable_from_src(self) -> None:
        from app.proposal.utils.odata import build_premature_path

        self.assertTrue(callable(build_premature_path))


class TestODataBackendImport(unittest.TestCase):
    def test_odata_proposal_backend_importable_from_src(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        self.assertTrue(callable(ODataProposalBackend))


class TestODataTransformImport(unittest.TestCase):
    def test_transform_odata_deals_importable_from_src(self) -> None:
        from app.proposal.utils.odata_transform import transform_odata_deals

        self.assertTrue(callable(transform_odata_deals))


if __name__ == "__main__":
    unittest.main()
