from __future__ import annotations

import json


from app.proposal.agent import _try_parse_as_proposal_response


class TestTryParseAsProposalResponse:
    def test_valid_awaiting_input_preserves_status(self) -> None:
        raw = json.dumps(
            {
                "status": "awaiting_input",
                "proposalCase": "amount_increase",
                "message": "Please provide company code",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "awaiting_input"
        assert result["proposalCase"] == "amount_increase"

    def test_valid_success_preserves_status(self) -> None:
        raw = json.dumps(
            {
                "status": "success",
                "proposalCase": "amount_increase",
                "message": "Proposal ready",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "success"
        assert result["proposalCase"] == "amount_increase"

    def test_valid_error_preserves_status(self) -> None:
        raw = json.dumps(
            {
                "status": "error",
                "proposalCase": "amount_increase",
                "message": "Something went wrong",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "error"

    def test_plain_text_falls_back_to_out_of_scope(self) -> None:
        raw = "Here are some thoughts about your request."
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "success"
        assert result["proposalCase"] == "out_of_scope"
        assert "thoughts" in result["message"]

    def test_json_with_extra_fields_still_preserves_status(self) -> None:
        raw = json.dumps(
            {
                "status": "awaiting_input",
                "proposalCase": "amount_increase",
                "message": "Need more info",
                "extraField": "this causes Pydantic extra=forbid to reject",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "awaiting_input"
        assert result["proposalCase"] == "amount_increase"

    def test_json_with_unknown_status_falls_back(self) -> None:
        raw = json.dumps(
            {
                "status": "banana",
                "proposalCase": "amount_increase",
                "message": "bad status",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "error"
        assert result["proposalCase"] == "out_of_scope"

    def test_json_with_unknown_case_falls_back(self) -> None:
        raw = json.dumps(
            {
                "status": "awaiting_input",
                "proposalCase": "nuclear_launch",
                "message": "bad case",
            }
        )
        result = json.loads(_try_parse_as_proposal_response(raw))
        assert result["status"] == "error"
        assert result["proposalCase"] == "out_of_scope"
