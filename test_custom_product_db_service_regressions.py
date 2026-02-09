#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import time

from app import app, db
import core.custom_product_db_service as custom_db
from core.custom_product_db_service import (
    get_product_payload,
    replace_product_lines,
    update_product_info,
)
from core.models import CustomProduct, CustomProductLine


def _unique_code(prefix: str) -> str:
    return f"{prefix}-{int(time.time() * 1_000_000)}"


def test_item_line_refreshes_latest_dataset_price(monkeypatch):
    with app.app_context():
        db.create_all()

        uid = 1
        product_code = _unique_code("TST-ITEM-SYNC")
        line_key = "item-1"

        update_product_info(uid, product_code, group_slug="cover")
        replace_product_lines(
            uid,
            product_code,
            [
                {
                    "line_key": line_key,
                    "line_kind": "item",
                    "dataset_key": "fake_ds",
                    "item_key": "A-001",
                    "item_name": "Fake Item",
                    "qty": 2,
                    "unit_price": 111,
                }
            ],
            group_slug="cover",
        )

        def _fake_item_detail(dataset_key, item_key, include_raw=True):
            if str(dataset_key) == "fake_ds" and str(item_key) == "A-001":
                return {
                    "ok": True,
                    "dataset_key": "fake_ds",
                    "item_key": "A-001",
                    "item_name": "Fake Item Updated",
                    "unit_price": 987654,
                }
            return {"ok": False}

        monkeypatch.setattr(custom_db, "get_item_detail_for_api", _fake_item_detail)

        payload = get_product_payload(uid, product_code, group_slug="cover", include_lines=True)
        assert payload.get("ok") is True

        lines = payload.get("lines") or []
        target = next((ln for ln in lines if str(ln.get("line_key")) == line_key), None)
        assert target is not None
        assert float(target.get("unit_price") or 0.0) == 987654.0
        assert str(target.get("item_name") or "") == "Fake Item Updated"

        product = CustomProduct.query.filter_by(product_code=product_code).first()
        assert product is not None

        db_line = CustomProductLine.query.filter_by(product_id=product.id, line_key=line_key).first()
        assert db_line is not None
        assert float(db_line.unit_price or 0.0) == 987654.0
        assert str(db_line.item_name or "") == "Fake Item Updated"


def test_replace_product_lines_deduplicates_line_keys():
    with app.app_context():
        db.create_all()

        uid = 1
        product_code = _unique_code("TST-DEDUPE")

        update_product_info(uid, product_code, group_slug="cover")
        out = replace_product_lines(
            uid,
            product_code,
            [
                {
                    "line_key": "GALVANIZE",
                    "line_kind": "galvanize",
                    "title": "گالوانیزه",
                    "qty": 1,
                    "thickness_mm": 2,
                    "payload": {"selected_line_keys": []},
                },
                {
                    "line_key": "GALVANIZE",
                    "line_kind": "galvanize",
                    "title": "گالوانیزه",
                    "qty": 1,
                    "thickness_mm": 4,
                    "payload": {"selected_line_keys": []},
                },
                {
                    "line_key": "GALV_TR",
                    "line_kind": "galvanize_transport",
                    "title": "حمل",
                    "qty": 1,
                    "unit_price": 100,
                },
                {
                    "line_key": "GALV_TR",
                    "line_kind": "galvanize_transport",
                    "title": "حمل",
                    "qty": 1,
                    "unit_price": 200,
                },
            ],
            group_slug="cover",
        )

        assert isinstance(out, dict) and out.get("ok") is True

        product = CustomProduct.query.filter_by(product_code=product_code).first()
        assert product is not None

        rows = CustomProductLine.query.filter_by(product_id=product.id).all()
        line_keys = [str(r.line_key or "") for r in rows]
        assert line_keys.count("GALVANIZE") == 1
        assert line_keys.count("GALV_TR") == 1

        galv = next((r for r in rows if str(r.line_key or "") == "GALVANIZE"), None)
        tr = next((r for r in rows if str(r.line_key or "") == "GALV_TR"), None)
        assert galv is not None and tr is not None
        assert float(galv.thickness_mm or 0.0) == 4.0
        assert float(tr.unit_price or 0.0) == 200.0
