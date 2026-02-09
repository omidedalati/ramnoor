from __future__ import annotations

import uuid

import pytest

from app import app, db
from core.custom_product_db_service import replace_product_lines
from core.models import CustomProduct, User


def test_supervisor_can_replace_lines_without_ownership() -> None:
    product_code = f"TST-NOTOWNER-{uuid.uuid4().hex[:8].upper()}"
    username_owner = f"tst_owner_{uuid.uuid4().hex[:8]}"
    username_supervisor = f"tst_super_{uuid.uuid4().hex[:8]}"

    with app.app_context():
        db.create_all()

        owner = User(username=username_owner, role="user", is_active=True)
        owner.set_password("x")
        supervisor = User(username=username_supervisor, role="supervisor", is_active=True)
        supervisor.set_password("x")

        db.session.add(owner)
        db.session.add(supervisor)
        db.session.commit()

        p = CustomProduct(
            product_code=product_code,
            group_slug="test",
            created_by_user_id=owner.id,
            name="",
            description="",
            include_galvanize=False,
            overhead_percent=0.0,
        )
        db.session.add(p)
        db.session.commit()

        lines = [
            {
                "line_key": "M1",
                "line_kind": "manual",
                "sort_order": 0,
                "title": "Manual",
                "description": "",
                "dataset_key": None,
                "item_key": None,
                "item_name": "",
                "qty": 2,
                "unit": "",
                "unit_price": 1000,
                "payload": {},
            }
        ]

        # Baseline: supervisor is not the owner
        with pytest.raises(PermissionError):
            replace_product_lines(supervisor.id, product_code, lines, allow_non_owner=False)

        # Expected: supervisor bypasses ownership when allow_non_owner=True
        out = replace_product_lines(supervisor.id, product_code, lines, allow_non_owner=True)
        assert out.get("ok") is True

