#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for dataset price selection logic:
- operation datasets: weight * global_price + wage
- name fallback in _find_row
"""
import pandas as pd

from core.custom_product_pricing import _row_price_per_kg_from_dataset, _find_row


def test_operation_dataset_total_price():
    meta = {
        "price_cols": ["اجرت", "قیمت_روز"],
        "weight_col": "وزن قطعه",
        "global_price_col": "قیمت_روز",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
    }
    row = {
        "وزن قطعه": 2.0,
        "قیمت_روز": 1000.0,
        "اجرت": 500.0,
    }
    price = _row_price_per_kg_from_dataset(row, meta)
    assert price == 2500.0


def test_find_row_by_name_fallback():
    meta = {"key_col": "كد كالا", "name_col": "نام کالا"}
    df = pd.DataFrame(
        [
            {"كد كالا": "1001", "نام کالا": "حباب افسانه"},
            {"كد كالا": "1002", "نام کالا": "رنگ ویژه"},
        ]
    )
    row = _find_row(df, meta, "حباب افسانه", "حباب افسانه")
    assert row is not None
    assert row.get("كد كالا") == "1001"


if __name__ == "__main__":
    all_ok = True
    all_ok = test_operation_dataset_total_price() and all_ok
    all_ok = test_find_row_by_name_fallback() and all_ok
    print("✅ Test passed" if all_ok else "❌ Test failed")
