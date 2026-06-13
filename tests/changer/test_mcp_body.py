from __future__ import annotations

import pytest

from app.changer.utils.mcp_body import build_create_main_flow_v4_body


def _make_template(
    *,
    local_currency: str = "EUR",
    nom_amt: float = 10000.0,
    nom_amt_crcy: str = "EUR",
    payt_amt: float = 10000.0,
    payt_amt_crcy: str = "EUR",
    position_amount: float = 0.0,
    pos_amt_crcy: str = "",
    in_lcl_crcy_payt_amt: float = 0.0,
    lcl_crcy_cnvrsn_rate: float = 0.0,
    payt_rate_in_pct: float = 100.0,
) -> dict[str, object]:
    return {
        "LocalCurrency": local_currency,
        "FinTransFlowNomAmt": nom_amt,
        "FinTransFlowNomAmtCrcy": nom_amt_crcy,
        "FinTransFlowPaytAmt": payt_amt,
        "FinTransFlowPaytAmtCrcy": payt_amt_crcy,
        "FinTransFlowPositionAmount": position_amount,
        "FinTransFlwPosAmtCrcy": pos_amt_crcy,
        "FinTransFlowInLoclCrcyPaytAmt": in_lcl_crcy_payt_amt,
        "FinTransFlowLoclCrcyCnvrsnRate": lcl_crcy_cnvrsn_rate,
        "FinTransPaytRateInPercent": payt_rate_in_pct,
    }


class TestBuildCreateMainFlowV4Body:
    def test_applies_eight_business_rules(self) -> None:
        template = _make_template(local_currency="EUR")

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1100",
            payt_amt="500.00",
            payt_amt_crcy="EUR",
            payment_date="2026-06-01",
        )

        # Rule 1: NomAmt = PaytAmt
        assert body["fintransflownomamt"] == 500.00
        # Rule 2: NomAmtCrcy = PaytAmtCrcy
        assert body["fintransflownomamtcrcy"] == "EUR"
        # Rule 3: payment_date = calc_date
        assert body["fintransflowpaymentdate"] == "2026-06-01"
        assert body["fintransflowcalculationdate"] == "2026-06-01"
        # Rule 4: PaytRateInPercent = 100
        assert body["fintranspaytrateinpercent"] == 100
        # Rule 5: PositionAmount = PaytAmt
        assert body["fintransflowpositionamount"] == 500.00
        # Rule 6: PosAmtCrcy = PaytAmtCrcy
        assert body["fintransflwposamtcrcy"] == "EUR"
        # Rule 7: LoclCrcyCnvrsnRate = 1 (same currency)
        assert body["fintransflowloclcrcycnvrsnrate"] == 1
        # Rule 8: InLoclCrcyPaytAmt = PaytAmt
        assert body["fintransflowinloclcrcypaytamt"] == 500.00

    def test_user_inputs_pass_through(self) -> None:
        template = _make_template()

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1200",
            payt_amt="1.50",
            payt_amt_crcy="EUR",
            payment_date="2026-06-15",
        )

        assert body["fintransflowtype"] == "1200"
        assert body["fintransflowpaytamt"] == 1.50
        assert body["fintransflowpaytamtcrcy"] == "EUR"

    def test_localcurrency_carried_from_template(self) -> None:
        template = _make_template(local_currency="EUR")

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1100",
            payt_amt="100.00",
            payt_amt_crcy="EUR",
            payment_date="2026-06-01",
        )

        assert body["localcurrency"] == "EUR"

    def test_zero_and_empty_constants_present(self) -> None:
        template = _make_template()

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1100",
            payt_amt="100.00",
            payt_amt_crcy="EUR",
            payment_date="2026-06-01",
        )

        assert body["paymentwithaccruedintrstamount"] == 0
        assert body["assignmentreference"] == ""
        assert body["fintransflwloclcrcyamtcalctype"] == ""
        assert body["flowcalcdateisexclusive"] is False
        assert body["flowcalcdateismonthend"] is False
        assert body["sap_messages"] == []

    def test_raises_on_currency_mismatch(self) -> None:
        template = _make_template(local_currency="USD")

        with pytest.raises(ValueError, match="LocalCurrency"):
            build_create_main_flow_v4_body(
                template_main_flow=template,
                flow_type="1100",
                payt_amt="500.00",
                payt_amt_crcy="EUR",
                payment_date="2026-06-01",
            )

    def test_currency_mismatch_message_names_both_currencies(self) -> None:
        template = _make_template(local_currency="USD")

        with pytest.raises(ValueError) as exc_info:
            build_create_main_flow_v4_body(
                template_main_flow=template,
                flow_type="1100",
                payt_amt="500.00",
                payt_amt_crcy="EUR",
                payment_date="2026-06-01",
            )

        msg = str(exc_info.value)
        assert "USD" in msg
        assert "EUR" in msg

    def test_raises_on_invalid_amount_format(self) -> None:
        template = _make_template()

        with pytest.raises(ValueError, match="payt_amt"):
            build_create_main_flow_v4_body(
                template_main_flow=template,
                flow_type="1100",
                payt_amt="not-a-number",
                payt_amt_crcy="EUR",
                payment_date="2026-06-01",
            )

    def test_raises_on_invalid_date_format(self) -> None:
        template = _make_template()

        with pytest.raises(ValueError, match="payment_date"):
            build_create_main_flow_v4_body(
                template_main_flow=template,
                flow_type="1100",
                payt_amt="500.00",
                payt_amt_crcy="EUR",
                payment_date="06/01/2026",
            )

    def test_raises_on_missing_localcurrency_in_template(self) -> None:
        template = _make_template()
        del template["LocalCurrency"]

        with pytest.raises(ValueError, match="LocalCurrency"):
            build_create_main_flow_v4_body(
                template_main_flow=template,
                flow_type="1100",
                payt_amt="500.00",
                payt_amt_crcy="EUR",
                payment_date="2026-06-01",
            )

    def test_amount_is_float_not_string(self) -> None:
        template = _make_template()

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1100",
            payt_amt="1.23",
            payt_amt_crcy="EUR",
            payment_date="2026-06-01",
        )

        assert isinstance(body["fintransflowpaytamt"], float)
        assert isinstance(body["fintransflownomamt"], float)
        assert isinstance(body["fintransflowpositionamount"], float)
        assert isinstance(body["fintransflowinloclcrcypaytamt"], float)

    def test_bool_fields_are_actual_bools(self) -> None:
        template = _make_template()

        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type="1100",
            payt_amt="100.00",
            payt_amt_crcy="EUR",
            payment_date="2026-06-01",
        )

        assert body["flowcalcdateisexclusive"] is False
        assert body["flowcalcdateismonthend"] is False
        # Distinct from string "false" / int 0
        assert not isinstance(body["flowcalcdateisexclusive"], str)
        assert not isinstance(body["flowcalcdateisexclusive"], int) or isinstance(
            body["flowcalcdateisexclusive"], bool
        )
