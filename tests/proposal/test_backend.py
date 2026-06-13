from __future__ import annotations

import unittest


class StubProposalBackendTests(unittest.IsolatedAsyncioTestCase):
    def _make_backend(self):
        from app.proposal.backend import StubProposalBackend

        return StubProposalBackend()

    def test_stub_backend_implements_protocol(self) -> None:
        from app.proposal.backend import ProposalBackend, StubProposalBackend

        backend = StubProposalBackend()
        self.assertIsInstance(backend, ProposalBackend)

    async def test_stub_amount_increase_returns_deals(self) -> None:
        backend = self._make_backend()
        result = await backend.fetch_deals(
            case="amount_increase",
            company_code="1000",
            product_type="loan",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-03-10",
        )
        self.assertIsInstance(result, dict)
        self.assertIn("amountIncreaseDeals", result)
        deals = result["amountIncreaseDeals"]
        self.assertGreater(len(deals), 0)

    async def test_stub_amount_increase_deal_has_all_fields(self) -> None:
        backend = self._make_backend()
        result = await backend.fetch_deals(
            case="amount_increase",
            company_code="1000",
            product_type="loan",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-03-10",
        )
        deal = result["amountIncreaseDeals"][0]
        self.assertIn("percentageRate", deal)
        self.assertIn("interestMarkupMarkdownValue", deal)
        self.assertIn("interestReference", deal)
        self.assertIn("estimatedInterestRate", deal)
        self.assertIn("interestCategory", deal)
        self.assertIn("interestCategoryName", deal)
        self.assertIn("companyCode", deal)
        self.assertIn("financialTransactionNumber", deal)

    async def test_stub_amount_increase_items_are_int(self) -> None:
        backend = self._make_backend()
        result = await backend.fetch_deals(
            case="amount_increase",
            company_code="1000",
            product_type="loan",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-03-10",
        )
        for deal in result["amountIncreaseDeals"]:
            self.assertIsInstance(deal["item"], int)

    async def test_stub_premature_returns_deals(self) -> None:
        backend = self._make_backend()
        result = await backend.fetch_deals(
            case="premature",
            company_code="1000",
            product_type="loan",
            currency_code="EUR",
            payment_date="2026-06-01",
            key_date="2026-03-10",
        )
        self.assertIn("prematureDeals", result)
        self.assertGreater(len(result["prematureDeals"]), 0)
        deal = result["prematureDeals"][0]
        self.assertIn("percentageRate", deal)
        self.assertIn("interestMarkupMarkdownValue", deal)
        self.assertIn("interestReference", deal)
        self.assertIn("estimatedInterestRate", deal)
        self.assertIn("interestCategory", deal)
        self.assertIn("interestCategoryName", deal)

    async def test_protocol_return_type_accepts_dict(self) -> None:
        from app.proposal.backend import ProposalBackend

        class DictBackend:
            async def fetch_deals(
                self, **kwargs: str
            ) -> dict[str, list[dict[str, str | int]]]:
                return {"amountIncreaseDeals": [{"item": 1}]}

        backend = DictBackend()
        self.assertIsInstance(backend, ProposalBackend)


if __name__ == "__main__":
    unittest.main()
