#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import uuid
import json
import io
import re
import base64
from typing import Tuple

import pandas as pd

from app import app, db
from core.archive_service import archive_product, recompute_archives_for_dataset_update
import core.custom_product_db_service as custom_db
import core.custom_product_pricing as pricing_core
import core.admin_service as admin_service
from core.custom_product_db_service import replace_product_lines, update_product_info
from core.models import CustomProductArchive, CustomProduct, CustomerOrder, User


def _make_user(role: str) -> Tuple[User, str]:
    username = f"tst_{role}_{uuid.uuid4().hex[:10]}"
    password = f"pw_{uuid.uuid4().hex[:10]}"
    user = User(username=username, role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user, password


def _login(client, username: str, password: str) -> None:
    resp = client.post(
        "/",
        data={"username": username, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)


def test_user_archive_group_with_blob_image_no_500() -> None:
    with app.app_context():
        db.create_all()
        user, password = _make_user("user")
        image_bytes = b"\x89PNG\r\n\x1a\n" + (b"blob" * 32)
        archive = archive_product(
            product_id=None,
            product_code=f"TST-ARCH-{uuid.uuid4().hex[:8].upper()}",
            product_name="Blob Image Product",
            product_desc="regression",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=image_bytes,
            primary_image_filename="blob.png",
            primary_image_mime="image/png",
            bom_json=[
                {
                    "line_key": "it-1",
                    "line_kind": "item",
                    "dataset_key": "pipe",
                    "item_key": "1008004",
                    "item_name": "Test Item",
                    "qty": 1,
                    "unit_price": 1000,
                }
            ],
            final_price=1000.0,
            total_weight_kg=1.0,
        )
        archive_id = int(archive.id)
        username = user.username

    with app.test_client() as client:
        _login(client, username, password)
        r1 = client.get("/archive/group/other")
        assert r1.status_code == 200
        r2 = client.get("/archive/group/other")
        assert r2.status_code == 200

    with app.app_context():
        stored = db.session.get(CustomProductArchive, archive_id)
        assert stored is not None
        assert isinstance(stored.primary_image_data, (bytes, bytearray, memoryview))
        assert bytes(stored.primary_image_data) == image_bytes


def test_admin_archive_pages_with_blob_image_no_mutation() -> None:
    with app.app_context():
        db.create_all()
        admin_user, password = _make_user("admin")
        image_bytes = b"\xff\xd8\xff" + (b"\x00\x01\x02\x03" * 64)
        archive = archive_product(
            product_id=None,
            product_code=f"TST-ADMIN-{uuid.uuid4().hex[:8].upper()}",
            product_name="Admin Blob Product",
            product_desc="regression",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=image_bytes,
            primary_image_filename="blob.jpg",
            primary_image_mime="image/jpeg",
            bom_json=[{"line_key": "m-1", "line_kind": "manual", "qty": 1, "unit_price": 500}],
            final_price=500.0,
            total_weight_kg=0.0,
        )
        archive_id = int(archive.id)
        username = admin_user.username

    with app.test_client() as client:
        _login(client, username, password)
        list_resp = client.get("/admin/archive/list")
        assert list_resp.status_code == 200
        detail_resp = client.get(f"/admin/archive/{archive_id}/view")
        assert detail_resp.status_code == 200
        edit_resp = client.get(f"/admin/archive/{archive_id}/edit")
        assert edit_resp.status_code == 200

    with app.app_context():
        stored = db.session.get(CustomProductArchive, archive_id)
        assert stored is not None
        assert isinstance(stored.primary_image_data, (bytes, bytearray, memoryview))
        assert bytes(stored.primary_image_data) == image_bytes


def test_supervisor_reads_and_updates_owner_settings_via_owner_uid() -> None:
    with app.app_context():
        db.create_all()
        owner, owner_pw = _make_user("user")
        supervisor, supervisor_pw = _make_user("supervisor")
        owner_id = int(owner.id)
        owner_username = owner.username
        supervisor_username = supervisor.username

    owner_payload = {
        "laser_lift_fee": 4321,
        "transport_to_galvanize_default": 987,
        "galvanize_price_per_kg_by_thickness_mm": {"2": 11, "3": 22, "4": 33},
    }

    with app.test_client() as owner_client:
        _login(owner_client, owner_username, owner_pw)
        set_resp = owner_client.post("/user/api/settings", json=owner_payload)
        assert set_resp.status_code == 200
        set_data = set_resp.get_json() or {}
        assert set_data.get("ok") is True

    with app.test_client() as supervisor_client:
        _login(supervisor_client, supervisor_username, supervisor_pw)

        get_resp = supervisor_client.get(f"/user/api/settings?owner_uid={owner_id}")
        assert get_resp.status_code == 200
        get_data = get_resp.get_json() or {}
        assert get_data.get("ok") is True
        settings = get_data.get("settings") or {}
        assert float(settings.get("laser_lift_fee") or 0.0) == 4321.0
        assert float(settings.get("transport_to_galvanize_default") or 0.0) == 987.0
        galv = settings.get("galvanize_price_per_kg_by_thickness_mm") or {}
        assert float(galv.get("2") or 0.0) == 11.0
        assert float(galv.get("3") or 0.0) == 22.0
        assert float(galv.get("4") or 0.0) == 33.0

        update_resp = supervisor_client.post(
            f"/user/api/settings?owner_uid={owner_id}",
            json={"transport_to_galvanize_default": 2222},
        )
        assert update_resp.status_code == 200
        update_data = update_resp.get_json() or {}
        assert update_data.get("ok") is True

    with app.test_client() as owner_client_check:
        _login(owner_client_check, owner_username, owner_pw)
        owner_get = owner_client_check.get("/user/api/settings")
        assert owner_get.status_code == 200
        owner_data = owner_get.get_json() or {}
        assert owner_data.get("ok") is True
        owner_settings = owner_data.get("settings") or {}
        assert float(owner_settings.get("transport_to_galvanize_default") or 0.0) == 2222.0


def test_custom_product_lines_api_refreshes_item_price_for_non_property_rows(monkeypatch) -> None:
    with app.app_context():
        db.create_all()
        user, password = _make_user("user")
        user_id = int(user.id)
        username = user.username
        product_code = f"TST-API-ITEM-{uuid.uuid4().hex[:8].upper()}"

        update_product_info(user_id, product_code, group_slug="other")
        replace_product_lines(
            user_id,
            product_code,
            [
                {
                    "line_key": "item-plain-1",
                    "line_kind": "item",
                    "dataset_key": "pipe",
                    "item_key": "1008004",
                    "item_name": "Plain Item",
                    "qty": 3,
                    "unit_price": 123,
                }
            ],
            group_slug="other",
        )

    def _fake_item_detail(dataset_key, item_key, include_raw=False):
        if str(dataset_key) == "pipe" and str(item_key) == "1008004":
            return {
                "ok": True,
                "dataset_key": "pipe",
                "item_key": "1008004",
                "item_name": "Plain Item Updated",
                "unit_price": 654321,
            }
        return {"ok": False}

    monkeypatch.setattr(custom_db, "get_item_detail_for_api", _fake_item_detail)

    with app.test_client() as client:
        _login(client, username, password)
        resp = client.get(f"/user/api/custom_product/lines?product_id={product_code}")
        assert resp.status_code == 200
        data = resp.get_json() or {}
        assert data.get("ok") is True
        lines = data.get("lines") or []
        target = next((ln for ln in lines if str(ln.get("line_key")) == "item-plain-1"), None)
        assert target is not None
        assert float(target.get("unit_price") or 0.0) == 654321.0
        assert str(target.get("item_name") or "") == "Plain Item Updated"


def test_end_to_end_user_archive_to_supervisor_finalize_flow() -> None:
    unique = uuid.uuid4().hex[:10]
    product_name = f"FLOW-PROD-{unique}"
    product_code = f"FLOW-CODE-{unique}"
    customer_name = f"Customer-{unique}"
    image_bytes = b"\xff\xd8\xff" + (b"\x10\x20\x30\x40" * 80)

    with app.app_context():
        db.create_all()
        user, user_pw = _make_user("user")
        supervisor, supervisor_pw = _make_user("supervisor")
        user_username = user.username
        supervisor_username = supervisor.username

    bom_lines = [
        {
            "line_key": "manual-1",
            "line_kind": "manual",
            "title": "خط تست",
            "qty": 2,
            "unit_price": 1500,
        }
    ]

    with app.test_client() as user_client:
        _login(user_client, user_username, user_pw)
        resp_create = user_client.post(
            f"/user/custom/other?product_id={product_code}",
            data={
                "product_name": product_name,
                "product_desc": "E2E flow test",
                "bom_json": json.dumps(bom_lines, ensure_ascii=False),
                "grand_total": "3000",
                "total_weight": "1.2",
                "main_image_index": "0",
                "product_images": (io.BytesIO(image_bytes), "flow.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        assert resp_create.status_code in (302, 303)

    with app.app_context():
        arch = (
            CustomProductArchive.query
            .filter_by(product_name=product_name)
            .order_by(CustomProductArchive.id.desc())
            .first()
        )
        assert arch is not None
        archive_id = int(arch.id)
        assert arch.group_slug == "other"
        assert isinstance(arch.primary_image_data, (bytes, bytearray, memoryview))

    with app.test_client() as supervisor_client:
        _login(supervisor_client, supervisor_username, supervisor_pw)

        r_group = supervisor_client.get("/supervisor/archives/other")
        assert r_group.status_code == 200

        r_approve = supervisor_client.post(
            "/supervisor/bom/approve_confirm",
            json={"archive_id": archive_id},
        )
        assert r_approve.status_code == 200
        approve_data = r_approve.get_json() or {}
        assert approve_data.get("ok") is True
        next_url = approve_data.get("next_url")
        assert isinstance(next_url, str) and next_url

        r_pricing_page = supervisor_client.get(next_url)
        assert r_pricing_page.status_code == 200

        r_submit = supervisor_client.post(
            f"/supervisor/pricing/{archive_id}/submit",
            json={
                "margin_json": {"base_product": 1.2},
                "market_diff": 1.1,
                "dollar_rate": 500000,
            },
        )
        assert r_submit.status_code == 200
        submit_data = r_submit.get_json() or {}
        assert submit_data.get("ok") is True

        r_finalize = supervisor_client.post(
            f"/supervisor/pricing/{archive_id}/finalize",
            data={
                "customer_name": customer_name,
                "margin_json": json.dumps({"base_product": 1.2}),
                "market_diff": "1.1",
                "dollar_rate": "500000",
            },
            follow_redirects=False,
        )
        assert r_finalize.status_code in (302, 303)
        location = r_finalize.headers.get("Location") or ""
        assert "/supervisor/customer-order/" in location
        assert location.endswith("/view")

        r_order = supervisor_client.get(location)
        assert r_order.status_code == 200

    with app.app_context():
        arch = db.session.get(CustomProductArchive, archive_id)
        assert arch is not None
        assert arch.status == "invoiced"
        assert arch.customer_name == customer_name
        assert float(arch.invoice_total or 0.0) >= 0.0
        assert isinstance(arch.primary_image_data, (bytes, bytearray, memoryview))

        order = (
            CustomerOrder.query
            .filter_by(archive_id=archive_id, customer_name=customer_name)
            .order_by(CustomerOrder.id.desc())
            .first()
        )
        assert order is not None

    with app.test_client() as user_client_after:
        _login(user_client_after, user_username, user_pw)
        r_archive_group = user_client_after.get("/archive/group/other")
        assert r_archive_group.status_code == 200
        r_archive_item = user_client_after.get(f"/archive/item/{archive_id}")
        assert r_archive_item.status_code == 200


def test_customer_order_discount_saved_and_overwritten_in_snapshot_json() -> None:
    unique = uuid.uuid4().hex[:10]
    customer_name = f"DISC-CUST-{unique}"
    product_name = f"DISC-PROD-{unique}"
    product_code = f"DISC-CODE-{unique}"

    with app.app_context():
        db.create_all()
        supervisor, supervisor_pw = _make_user("supervisor")
        supervisor_username = supervisor.username

        arch = archive_product(
            product_id=None,
            product_code=product_code,
            product_name=product_name,
            product_desc="discount test",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=[
                {
                    "line_key": "row-1",
                    "line_kind": "manual",
                    "title": "ردیف تست",
                    "qty": 2,
                    "unit_price": 500000,
                }
            ],
            final_price=1000000.0,
            total_weight_kg=0.0,
        )

        order = CustomerOrder(
            archive_id=int(arch.id),
            customer_name=customer_name,
            supervisor_id=int(supervisor.id),
            order_status="invoiced",
            snapshot_json={
                "product": {
                    "id": int(arch.id),
                    "product_code": product_code,
                    "product_name": product_name,
                },
                "bom_json": arch.bom_json or [],
                "pricing": {
                    "invoice_total": 1000000.0,
                    "base_total": 1000000.0,
                    "weight_obligation_markup": 0.0,
                },
            },
        )
        db.session.add(order)
        db.session.commit()
        order_id = int(order.id)

    with app.test_client() as client:
        _login(client, supervisor_username, supervisor_pw)

        r_page = client.get(f"/supervisor/customer-order/{order_id}", follow_redirects=False)
        assert r_page.status_code in (302, 303)
        assert (r_page.headers.get("Location") or "").endswith(f"/supervisor/customer-order/{order_id}/view")

        r_save_1 = client.post(
            f"/supervisor/customer-order/{order_id}/discount",
            data={"discount_percent": "10"},
            follow_redirects=False,
        )
        assert r_save_1.status_code in (302, 303)

    with app.app_context():
        saved_1 = db.session.get(CustomerOrder, order_id)
        assert saved_1 is not None
        pricing_1 = ((saved_1.snapshot_json or {}).get("pricing") or {})
        discount_1 = pricing_1.get("discount") or {}
        assert float(discount_1.get("percent") or 0.0) == 10.0
        assert float(discount_1.get("amount") or 0.0) == 100000.0
        assert float(discount_1.get("final_after_discount") or 0.0) == 900000.0
        applied_at_1 = str(discount_1.get("applied_at") or "")
        assert applied_at_1

    with app.test_client() as client:
        _login(client, supervisor_username, supervisor_pw)
        r_save_2 = client.post(
            f"/supervisor/customer-order/{order_id}/discount",
            data={"discount_percent": "15"},
            follow_redirects=False,
        )
        assert r_save_2.status_code in (302, 303)

    with app.app_context():
        saved_2 = db.session.get(CustomerOrder, order_id)
        assert saved_2 is not None
        pricing_2 = ((saved_2.snapshot_json or {}).get("pricing") or {})
        discount_2 = pricing_2.get("discount") or {}
        assert float(discount_2.get("percent") or 0.0) == 15.0
        assert float(discount_2.get("amount") or 0.0) == 150000.0
        assert float(discount_2.get("final_after_discount") or 0.0) == 850000.0
        applied_at_2 = str(discount_2.get("applied_at") or "")
        assert applied_at_2
        assert applied_at_2 != applied_at_1


def test_supervisor_customer_pricing_renders_weight_from_operation_datasets(monkeypatch) -> None:
    unique = uuid.uuid4().hex[:10]
    product_code = f"WGT-CODE-{unique}"
    product_name = f"WGT-PROD-{unique}"

    def _k(raw: str, fallback: str) -> str:
        txt = str(raw or "").strip()
        return txt or fallback

    def _make_row(dataset_key: str, item_key: str, item_name: str, piece_weight: float, global_price: float, wage: float):
        meta = dict(pricing_core.FILES.get(dataset_key) or {})
        row = {
            _k(meta.get("key_col"), "item_key"): item_key,
            _k(meta.get("name_col"), "item_name"): item_name,
            _k(meta.get("weight_col"), "weight_col"): piece_weight,
            _k(meta.get("global_price_col"), "global_price_col"): global_price,
        }
        for col in (meta.get("price_cols") or []):
            col_name = str(col or "")
            if not col_name or col_name == str(meta.get("global_price_col") or ""):
                continue
            row[col_name] = wage
            break
        return row

    dataset_rows = {
        "extrude": _make_row("extrude", "EX-1", "extrude item", 2.5, 1000.0, 500.0),
        "diecast": _make_row("diecast", "DC-1", "diecast item", 1.2, 2000.0, 100.0),
        "casting": _make_row("casting", "CA-1", "casting item", 0.8, 1500.0, 50.0),
        "kesheshi": _make_row("kesheshi", "KE-1", "kesheshi item", 1.1, 1800.0, 30.0),
    }

    def _fake_load_table(dataset_key: str):
        if dataset_key in dataset_rows:
            return pd.DataFrame([dataset_rows[dataset_key]]), dict(pricing_core.FILES.get(dataset_key) or {})
        return pd.DataFrame([]), dict(pricing_core.FILES.get(dataset_key) or {})

    monkeypatch.setattr(pricing_core, "load_table", _fake_load_table)

    with app.app_context():
        db.create_all()
        supervisor, supervisor_pw = _make_user("supervisor")
        supervisor_username = supervisor.username

        bom_lines = [
            {"line_kind": "item", "line_key": "L1", "dataset_key": "extrude", "item_key": "EX-1", "qty": 2},
            {"line_kind": "item", "line_key": "L2", "dataset_key": "diecast", "item_key": "DC-1", "qty": 3},
            {"line_kind": "item", "line_key": "L3", "dataset_key": "casting", "item_key": "CA-1", "qty": 4},
            {"line_kind": "item", "line_key": "L4", "dataset_key": "kesheshi", "item_key": "KE-1", "qty": 1},
        ]
        arch = archive_product(
            product_id=None,
            product_code=product_code,
            product_name=product_name,
            product_desc="weight route test",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=bom_lines,
            final_price=0.0,
            total_weight_kg=0.0,
        )
        archive_id = int(arch.id)

    with app.test_client() as supervisor_client:
        _login(supervisor_client, supervisor_username, supervisor_pw)
        resp = supervisor_client.get(f"/supervisor/pricing/{archive_id}")
        assert resp.status_code == 200

        html = resp.get_data(as_text=True)
        match = re.search(r"const\s+weightTotal\s*=\s*Number\(([-+]?\d*\.?\d+)\s*\|\|\s*0\);", html)
        assert match is not None

        rendered_weight = float(match.group(1))
        # expected: 2*2.5 + 3*1.2 + 4*0.8 + 1*1.1 = 12.9
        assert abs(rendered_weight - 12.9) < 1e-9


def test_recompute_archive_refreshes_operation_dataset_line_by_name(monkeypatch) -> None:
    meta = dict(admin_service.FILES.get("casting") or {})
    row = {
        str(meta.get("key_col") or "item_key"): "CA-77",
        str(meta.get("name_col") or "item_name"): "casting-by-name",
        str(meta.get("weight_col") or "وزن قطعه"): 0.5,
        str(meta.get("global_price_col") or "قیمت_هر_کیلو"): 1000.0,
        "اجرت": 100.0,
    }

    def _fake_load_table(dataset_key: str):
        if str(dataset_key) == "casting":
            return pd.DataFrame([row]), dict(admin_service.FILES.get("casting") or {})
        return pd.DataFrame([]), dict(admin_service.FILES.get(dataset_key) or {})

    monkeypatch.setattr(pricing_core, "load_table", _fake_load_table)
    monkeypatch.setattr(admin_service, "load_table", _fake_load_table)

    with app.app_context():
        db.create_all()
        arch = archive_product(
            product_id=None,
            product_code=f"TST-RFR-NAME-{uuid.uuid4().hex[:8].upper()}",
            product_name="refresh-name",
            product_desc="regression",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=[
                {
                    "line_kind": "item",
                    "dataset_key": "casting",
                    "item_key": "",
                    "item_name": "casting-by-name",
                    "qty": 2,
                    "unit_price": 10,
                }
            ],
            final_price=20.0,
            total_weight_kg=0.0,
        )
        archive_id = int(arch.id)

        updated = recompute_archives_for_dataset_update("casting", ["casting-by-name"])
        assert updated >= 1

        fresh = db.session.get(CustomProductArchive, archive_id)
        assert fresh is not None
        line = (fresh.bom_json or [])[0]
        # dataset price for casting row: (0.5 * 1000) + 100 = 600, qty=2 => total 1200
        assert abs(float(line.get("unit_price") or 0.0) - 600.0) < 1e-9
        assert abs(float(fresh.final_price or 0.0) - 1200.0) < 1e-9


def test_recompute_archive_refreshes_without_line_key_using_normalized_item_key(monkeypatch) -> None:
    meta = dict(admin_service.FILES.get("paint") or {})
    row = {
        str(meta.get("key_col") or "item_key"): "1001",
        str(meta.get("name_col") or "item_name"): "paint-normalized",
        "قیمت_کیلو": 700.0,
    }

    def _fake_load_table(dataset_key: str):
        if str(dataset_key) == "paint":
            return pd.DataFrame([row]), dict(admin_service.FILES.get("paint") or {})
        return pd.DataFrame([]), dict(admin_service.FILES.get(dataset_key) or {})

    monkeypatch.setattr(pricing_core, "load_table", _fake_load_table)
    monkeypatch.setattr(admin_service, "load_table", _fake_load_table)

    with app.app_context():
        db.create_all()
        arch = archive_product(
            product_id=None,
            product_code=f"TST-RFR-NORM-{uuid.uuid4().hex[:8].upper()}",
            product_name="refresh-norm",
            product_desc="regression",
            group_slug="other",
            subcategory_slug="misc",
            primary_image_data=None,
            primary_image_filename="",
            primary_image_mime="image/jpeg",
            bom_json=[
                {
                    "line_kind": "item",
                    "dataset_key": "paint",
                    "item_key": "1001.0",
                    "item_name": "paint-normalized",
                    "qty": 1,
                    "unit_price": 5,
                }
            ],
            final_price=5.0,
            total_weight_kg=0.0,
        )
        archive_id = int(arch.id)

        updated = recompute_archives_for_dataset_update("paint", ["1001"])
        assert updated >= 1

        fresh = db.session.get(CustomProductArchive, archive_id)
        assert fresh is not None
        line = (fresh.bom_json or [])[0]
        assert abs(float(line.get("unit_price") or 0.0) - 700.0) < 1e-9
        assert abs(float(fresh.final_price or 0.0) - 700.0) < 1e-9


def test_archive_image_snapshots_stay_isolated_between_archives() -> None:
    unique = uuid.uuid4().hex[:10]
    username = ""
    password = ""
    first_name = f"IMG-SNAP-1-{unique}"
    second_name = f"IMG-SNAP-2-{unique}"
    base_product_code = f"OTHER-CUSTOM-{unique}"

    image_a = (b"\xff\xd8\xff" + (b"A" * 48))
    image_b = (b"\xff\xd8\xff" + (b"B" * 48))

    with app.app_context():
        db.create_all()
        user, user_pw = _make_user("user")
        username = user.username
        password = user_pw

    with app.test_client() as client:
        _login(client, username, password)

        r1 = client.post(
            f"/user/custom/other?product_id={base_product_code}",
            data={
                "product_name": first_name,
                "product_desc": "archive one",
                "bom_json": json.dumps([], ensure_ascii=False),
                "main_image_index": "0",
                "product_images": (io.BytesIO(image_a), "a.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        assert r1.status_code in (302, 303)

        r2 = client.post(
            f"/user/custom/other?product_id={base_product_code}",
            data={
                "product_name": second_name,
                "product_desc": "archive two",
                "bom_json": json.dumps([], ensure_ascii=False),
                "main_image_index": "0",
                "product_images": (io.BytesIO(image_b), "b.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        assert r2.status_code in (302, 303)

        with app.app_context():
            arch1 = (
                CustomProductArchive.query
                .filter_by(product_name=first_name)
                .order_by(CustomProductArchive.id.desc())
                .first()
            )
            arch2 = (
                CustomProductArchive.query
                .filter_by(product_name=second_name)
                .order_by(CustomProductArchive.id.desc())
                .first()
            )
            assert arch1 is not None
            assert arch2 is not None
            assert int(arch1.original_product_id or 0) > 0
            assert int(arch2.original_product_id or 0) > 0
            assert int(arch1.original_product_id) != int(arch2.original_product_id)

            product1 = db.session.get(CustomProduct, int(arch1.original_product_id))
            product2 = db.session.get(CustomProduct, int(arch2.original_product_id))
            assert product1 is not None and product1.product_code == arch1.product_code
            assert product2 is not None and product2.product_code == arch2.product_code

            arch1_id = int(arch1.id)
            arch2_id = int(arch2.id)
            arch1_code = str(arch1.product_code)
            arch2_code = str(arch2.product_code)

        a_resp = client.get(
            f"/user/api/custom_product/attachments?archive_id={arch1_id}&product_id={arch1_code}"
        )
        b_resp = client.get(
            f"/user/api/custom_product/attachments?archive_id={arch2_id}&product_id={arch2_code}"
        )
        assert a_resp.status_code == 200
        assert b_resp.status_code == 200

        a_payload = a_resp.get_json() or {}
        b_payload = b_resp.get_json() or {}
        assert a_payload.get("ok") is True
        assert b_payload.get("ok") is True

        a_attachments = a_payload.get("attachments") or []
        b_attachments = b_payload.get("attachments") or []
        assert len(a_attachments) >= 1
        assert len(b_attachments) >= 1

        a_primary = next((x for x in a_attachments if x.get("is_primary")), a_attachments[0])
        b_primary = next((x for x in b_attachments if x.get("is_primary")), b_attachments[0])
        a_blob = base64.b64decode(a_primary.get("data_b64") or "")
        b_blob = base64.b64decode(b_primary.get("data_b64") or "")

        assert a_blob == image_a
        assert b_blob == image_b
