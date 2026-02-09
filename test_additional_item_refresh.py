#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test: additional_item lines should refresh price/weight from archive on compute_product.
"""
import time

from app import app, db
from core.models import CustomProduct, CustomProductLine, CustomProductArchive, User
from core.custom_product_db_service import compute_product


def test_additional_item_refresh_from_archive():
    with app.app_context():
        db.create_all()

        suffix = str(int(time.time()))

        # user
        user = User(username=f"test_add_user_{suffix}")
        user.set_password("x")
        db.session.add(user)
        db.session.commit()

        # archive item (source)
        arch = CustomProductArchive(
            product_code=f"ARCH-ADD-{suffix}",
            product_name="کاور تست",
            product_desc="کاور تستی",
            group_slug="cover",
            subcategory_slug="test",
            bom_json=[],
            final_price=1000.0,
            total_weight_kg=10.0,
            created_by_user_id=user.id,
        )
        db.session.add(arch)
        db.session.commit()

        # custom product with additional_item line (stale values)
        product = CustomProduct(
            product_code=f"CUSTOM-ADD-{suffix}",
            group_slug="custom",
            name="محصول تست",
            created_by_user_id=user.id,
        )
        db.session.add(product)
        db.session.commit()

        line = CustomProductLine(
            product_id=product.id,
            line_key=f"additional-cover-{arch.id}",
            line_kind="additional_item",
            title="کاور قدیمی",
            description="قدیمی",
            qty=1.0,
            unit_price=500.0,
            weight_kg=5.0,
            payload_json={"original_id": arch.id},
        )
        db.session.add(line)
        db.session.commit()

        # update archive (simulate edit by user/supervisor)
        arch.final_price = 2000.0
        arch.total_weight_kg = 20.0
        db.session.add(arch)
        db.session.commit()

        # compute (should refresh from archive)
        result = compute_product(product, user_id=user.id, include_lines=True)
        lines = result.get("lines") or []
        add_line = next((ln for ln in lines if ln.get("line_kind") == "additional_item"), None)

        assert add_line is not None
        unit_price = float(add_line.get("unit_price") or 0.0)
        weight_kg = float(add_line.get("weight_kg") or 0.0)
        assert unit_price == 2000.0
        assert weight_kg == 20.0

        totals = result.get("totals") or {}
        assert float(totals.get("additional_items_total") or 0.0) == 2000.0


if __name__ == "__main__":
    test_additional_item_refresh_from_archive()
