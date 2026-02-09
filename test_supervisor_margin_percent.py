from core.custom_product_pricing import apply_supervisor_margins


def test_apply_supervisor_margins_percent_mode() -> None:
    result = apply_supervisor_margins(
        base_total=1000.0,
        extra_items=[{"line_key": "A1", "base_total": 500.0}],
        margin_dict={"__mode": "percent", "base_product": 20.0, "additional:A1": 10.0},
        weight_total=0.0,
        market_diff=0.0,
        dollar_rate=1.0,
    )

    assert result["priced_base"] == 1200.0
    assert result["priced_extras_total"] == 550.0
    assert result["invoice_total"] == 1750.0
    assert result["profit_total"] == 250.0


def test_apply_supervisor_margins_legacy_coefficient_mode() -> None:
    result = apply_supervisor_margins(
        base_total=1000.0,
        extra_items=[{"line_key": "A1", "base_total": 500.0}],
        margin_dict={"base_product": 1.2, "additional:A1": 1.1},
        weight_total=0.0,
        market_diff=0.0,
        dollar_rate=1.0,
    )

    assert result["priced_base"] == 1200.0
    assert result["priced_extras_total"] == 550.0
    assert result["invoice_total"] == 1750.0
    assert result["profit_total"] == 250.0
