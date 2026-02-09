#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test: archived items auto refresh on fetch (price/weight updated).
"""
import time

from app import app, db
from core.models import CustomProductArchive
from core.archive_service import get_archive_item


def test_archive_auto_refresh_on_fetch():
    with app.app_context():
        db.create_all()

        suffix = str(int(time.time()))

        source = CustomProductArchive(
            product_code=f"ARCH-SRC-{suffix}",
            product_name="کاور مرجع",
            product_desc="مرجع",
            group_slug="cover",
            subcategory_slug="test",
            bom_json=[],
            final_price=1000.0,
            total_weight_kg=2.0,
        )
        db.session.add(source)
        db.session.commit()

        bom = [
            {
                "line_key": f"additional-cover-{source.id}",
                "line_kind": "additional_item",
                "title": "کاور مرجع",
                "qty": 1,
                "unit_price": 1000,
                "weight_kg": 2.0,
                "payload": {"original_id": source.id},
            }
        ]

        arch = CustomProductArchive(
            product_code=f"ARCH-AUTO-{suffix}",
            product_name="محصول تست",
            product_desc="تست رفرش خودکار",
            group_slug="cover",
            subcategory_slug="test",
            bom_json=bom,
            final_price=0.0,
            total_weight_kg=0.0,
        )
        db.session.add(arch)
        db.session.commit()

        # Fetch via service (should auto-refresh)
        item = get_archive_item(arch.id)
        assert item is not None

        # Reload from DB to ensure persisted
        refreshed = db.session.get(CustomProductArchive, arch.id)
        assert refreshed is not None

        # update source archive to simulate cover price change
        source.final_price = 2000.0
        source.total_weight_kg = 5.0
        db.session.add(source)
        db.session.commit()

        # re-fetch to trigger auto refresh
        _ = get_archive_item(arch.id)
        refreshed = db.session.get(CustomProductArchive, arch.id)
        assert refreshed is not None
        assert float(refreshed.final_price or 0.0) == 2000.0
        assert float(refreshed.total_weight_kg or 0.0) == 5.0


if __name__ == "__main__":
    test_archive_auto_refresh_on_fetch()
