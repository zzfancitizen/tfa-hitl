from __future__ import annotations

import json
import unittest

from pydantic import ValidationError


class CaseContextTests(unittest.TestCase):
    def test_construction_with_empty_defaults(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext()
        self.assertEqual(ctx.fields, {})

    def test_construction_with_fields(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(
            fields={
                "case_type": "amount_increase",
                "company_code": "1000",
                "currency_code": "EUR",
            }
        )
        self.assertEqual(ctx.fields["case_type"], "amount_increase")
        self.assertEqual(ctx.fields["company_code"], "1000")
        self.assertEqual(ctx.fields["currency_code"], "EUR")

    def test_frozen_immutability(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(fields={"company_code": "1000"})
        with self.assertRaises(ValidationError):
            ctx.fields = {"company_code": "2000"}  # type: ignore[misc]

    def test_fields_reference_is_not_reassignable(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(fields={"company_code": "1000"})
        with self.assertRaises(ValidationError):
            ctx.fields = {"company_code": "9999"}  # type: ignore[misc]

    def test_merge_creates_updated_copy(self) -> None:
        from app.common.types import CaseContext

        original = CaseContext(
            fields={
                "company_code": "1000",
                "case_type": "amount_increase",
            }
        )
        merged = CaseContext(fields={**original.fields, "increase_amount": "500000.00"})
        self.assertEqual(merged.fields["increase_amount"], "500000.00")
        self.assertEqual(merged.fields["company_code"], "1000")
        self.assertNotIn("increase_amount", original.fields)

    def test_serialization_round_trip(self) -> None:
        from app.common.types import CaseContext

        original = CaseContext(
            fields={
                "case_type": "amount_increase",
                "company_code": "1000",
                "product_type": "loan",
                "currency_code": "EUR",
                "increase_amount": "500000.00",
                "payment_date": "2026-06-01",
            }
        )
        data = json.loads(original.model_dump_json())
        restored = CaseContext(**data)
        self.assertEqual(restored, original)

    def test_extra_top_level_fields_are_forbidden(self) -> None:
        from app.common.types import CaseContext

        with self.assertRaises(ValidationError):
            CaseContext(unknown_field="value")  # type: ignore[call-arg]

    def test_arbitrary_keys_allowed_in_fields(self) -> None:
        from app.common.types import CaseContext

        ctx = CaseContext(
            fields={
                "startTerm": "2026-01-01",
                "endTerm": "2027-01-01",
                "amountInTransactionCurrency": "1000000.00",
                "companyCodeName": "Acme Corp",
            }
        )
        self.assertEqual(ctx.fields["startTerm"], "2026-01-01")
        self.assertEqual(ctx.fields["companyCodeName"], "Acme Corp")


if __name__ == "__main__":
    unittest.main()
