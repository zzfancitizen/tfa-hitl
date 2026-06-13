from __future__ import annotations

import pytest
from pydantic import ValidationError


class TestChangerResponse:
    def test_round_trip_json(self) -> None:
        from app.changer.types import ChangerResponse

        response = ChangerResponse(
            status="success", message="done", changeCase="amount_increase"
        )
        restored = ChangerResponse.model_validate_json(response.model_dump_json())
        assert restored == response

    def test_frozen_immutability(self) -> None:
        from app.changer.types import ChangerResponse

        response = ChangerResponse(status="success", changeCase="amount_increase")
        with pytest.raises(ValidationError):
            response.status = "error"  # type: ignore[misc]

    def test_rejects_invalid_status(self) -> None:
        from app.changer.types import ChangerResponse

        with pytest.raises(ValidationError):
            ChangerResponse(
                status="invalid_status",  # type: ignore[arg-type]
                changeCase="amount_increase",
            )

    def test_defaults(self) -> None:
        from app.changer.types import ChangerResponse

        response = ChangerResponse(
            status="awaiting_input", changeCase="amount_increase"
        )
        assert response.message == ""

    @pytest.mark.parametrize(
        "status",
        ["success", "awaiting_input", "followup", "error", "await_confirm"],
    )
    def test_all_valid_statuses(self, status: str) -> None:
        from app.changer.types import ChangerResponse

        response = ChangerResponse(status=status, changeCase="amount_increase")
        assert response.status == status

    def test_change_case_rejects_invalid(self) -> None:
        from app.changer.types import ChangerResponse

        with pytest.raises(ValidationError):
            ChangerResponse(status="success", changeCase="invalid_case")
