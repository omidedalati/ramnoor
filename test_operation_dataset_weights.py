#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import pandas as pd
import pytest

import core.custom_product_pricing as pricing
import core.admin_service as admin_service
from core.models import CustomProductSettings


def _fake_ds_meta(dataset_key: str):
    return dict(pricing.FILES.get(dataset_key) or {})


def test_operation_dataset_piece_weight_flows_to_totals(monkeypatch):
    def make_row(dataset_key: str, item_key: str, item_name: str, piece_weight: float, global_price: float, wage: float):
        meta = _fake_ds_meta(dataset_key)
        price_cols = list(meta.get("price_cols") or [])
        row = {
            to_key(meta.get("key_col"), "item_key"): item_key,
            to_key(meta.get("name_col"), "item_name"): item_name,
            to_key(meta.get("weight_col"), "weight_col"): piece_weight,
            to_key(meta.get("global_price_col"), "global_price_col"): global_price,
        }
        for col in price_cols:
            col_name = str(col or "")
            if not col_name or col_name == str(meta.get("global_price_col") or ""):
                continue
            row[col_name] = wage
            break
        return row

    def to_key(raw, fallback):
        txt = str(raw or "").strip()
        return txt or fallback

    dataset_rows = {
        "extrude": make_row("extrude", "EX-1", "extrude item", 2.5, 1000.0, 500.0),
        "diecast": make_row("diecast", "DC-1", "diecast item", 1.2, 2000.0, 100.0),
        "casting": make_row("casting", "CA-1", "casting item", 0.8, 1500.0, 50.0),
        "kesheshi": make_row("kesheshi", "KE-1", "kesheshi item", 1.1, 1800.0, 30.0),
    }

    def fake_load_table(dataset_key: str):
        row = dataset_rows[dataset_key]
        meta = _fake_ds_meta(dataset_key)
        return pd.DataFrame([row]), meta

    monkeypatch.setattr(pricing, "load_table", fake_load_table)

    lines = [
        {"line_kind": "item", "line_key": "L1", "dataset_key": "extrude", "item_key": "EX-1", "qty": 2},
        {"line_kind": "item", "line_key": "L2", "dataset_key": "diecast", "item_key": "DC-1", "qty": 3},
        {"line_kind": "item", "line_key": "L3", "dataset_key": "casting", "item_key": "CA-1", "qty": 4},
        {"line_kind": "item", "line_key": "L4", "dataset_key": "kesheshi", "item_key": "KE-1", "qty": 1},
    ]

    out = pricing.compute_pricing(
        bom_lines=lines,
        settings=CustomProductSettings(),
        include_galvanize=False,
        overhead_percent=0,
    )

    weights = {str(ln.get("line_key")): float(ln.get("weight_kg") or 0.0) for ln in out.get("computed_lines", [])}
    assert weights["L1"] == pytest.approx(5.0)
    assert weights["L2"] == pytest.approx(3.6)
    assert weights["L3"] == pytest.approx(3.2)
    assert weights["L4"] == pytest.approx(1.1)
    assert float(out["totals"]["total_weight_kg"]) == pytest.approx(12.9)


def test_explicit_weight_keeps_priority_over_dataset_weight(monkeypatch):
    def fake_load_table(dataset_key: str):
        meta = _fake_ds_meta(dataset_key)
        row = {
            str(meta.get("key_col") or "item_key"): "EX-1",
            str(meta.get("name_col") or "item_name"): "extrude item",
            str(meta.get("weight_col") or "weight_col"): 2.5,
            str(meta.get("global_price_col") or "global_price_col"): 1000.0,
            "اجرت": 500.0,
        }
        return pd.DataFrame([row]), meta

    monkeypatch.setattr(pricing, "load_table", fake_load_table)

    lines = [
        {
            "line_kind": "item",
            "line_key": "L1",
            "dataset_key": "extrude",
            "item_key": "EX-1",
            "qty": 2,
            "weight_kg": 9.0,
        }
    ]

    out = pricing.compute_pricing(
        bom_lines=lines,
        settings=CustomProductSettings(),
        include_galvanize=False,
        overhead_percent=0,
    )

    assert float(out["computed_lines"][0]["weight_kg"]) == 9.0
    assert float(out["totals"]["total_weight_kg"]) == 9.0


def test_dataset_items_api_includes_operation_piece_weight(monkeypatch):
    meta = dict(admin_service.FILES.get("extrude") or {})

    def fake_load_table(dataset_key: str):
        row = {
            str(meta.get("key_col") or "item_key"): "EX-1",
            str(meta.get("name_col") or "item_name"): "Extrude One",
            str(meta.get("weight_col") or "weight_col"): 2.5,
            str(meta.get("global_price_col") or "global_price_col"): 1000.0,
            "اجرت": 500.0,
        }
        return pd.DataFrame([row]), meta

    monkeypatch.setattr(admin_service, "load_table", fake_load_table)

    out = admin_service.get_dataset_items_for_api("extrude")
    assert out.get("ok") is True
    assert isinstance(out.get("items"), list) and out["items"]

    item = out["items"][0]
    assert float(item.get("weight_piece_kg") or 0.0) == pytest.approx(2.5)
    assert float(item.get("global_price_per_kg") or 0.0) == pytest.approx(1000.0)
