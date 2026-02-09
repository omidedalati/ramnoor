# supervisor/pricing_routes.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from flask import Blueprint, render_template, redirect, url_for, request, jsonify, session, flash
from flask_login import current_user

from core.db import db
from core.models import CustomProductArchive, CustomProductSettings, CustomerOrder
from core.custom_product_pricing import compute_pricing, apply_supervisor_margins
from core.archive_service import sync_supervisor_changes_to_user_archive
from core.common import now_utc_plus_0330, to_jalali_str

supervisor_pricing_bp = Blueprint("supervisor_pricing", __name__)


def require_supervisor():
    if session.get("role") != "supervisor":
        return redirect(url_for("login"))
    return None


def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        v = float(x)
        return v if v == v else default
    except Exception:
        return default


_DIGIT_MAP = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def _parse_percent(raw: Any, default: float = 0.0) -> float:
    txt = str(raw or "").translate(_DIGIT_MAP).replace(",", "").strip()
    if not txt:
        v = default
    else:
        v = _safe_float(txt, default)
    if v < 0:
        return 0.0
    if v > 100:
        return 100.0
    return float(v)


def _normalize_margin_payload(raw_margin: Any, raw_mode: Any = None) -> Dict[str, Any]:
    margin_dict = raw_margin if isinstance(raw_margin, dict) else {}
    out: Dict[str, Any] = {}
    for k, v in margin_dict.items():
        key = str(k or "").strip()
        if not key or key == "__mode":
            continue
        out[key] = _safe_float(v, 0.0)

    mode_text = str(raw_mode or margin_dict.get("__mode") or "").strip().lower()
    if mode_text in {"percent", "coefficient"}:
        out["__mode"] = mode_text
    return out


def _get_or_create_settings(user_id: int) -> CustomProductSettings:
    st = CustomProductSettings.query.filter_by(user_id=user_id).first()
    if st is not None:
        return st
    st = CustomProductSettings(user_id=user_id)
    db.session.add(st)
    db.session.commit()
    return st


def _normalize_customer_name(raw_name: str) -> str:
    name = (raw_name or "").strip()
    if not name:
        return ""
    try:
        existing = db.session.query(CustomerOrder.customer_name).distinct().all()
        normalized_map = {str(n[0]).strip().lower(): str(n[0]).strip() for n in existing if n and n[0]}
        key = name.lower()
        return normalized_map.get(key, name)
    except Exception:
        return name


def _build_pricing_context(archive: CustomProductArchive, supervisor_id: int) -> Dict[str, Any]:
    st = _get_or_create_settings(supervisor_id)
    bom = archive.bom_json or []

    # compute base totals (exclude galvanize in pricing stage)
    result = compute_pricing(
        bom_lines=bom,
        settings=st,
        include_galvanize=False,
        overhead_percent=0.0,
    )
    totals = result.get("totals") or {}

    base_total = _safe_float(totals.get("subtotal_before_overhead"), 0.0)
    weight_total = _safe_float(totals.get("total_weight_kg"), 0.0)

    extra_items = []
    for ln in (bom or []):
        if not isinstance(ln, dict):
            continue
        if str(ln.get("line_kind")) != "additional_item":
            continue
        qty = _safe_float(ln.get("qty", 1), 1.0)
        unit_price = _safe_float(ln.get("unit_price", 0), 0.0)
        base_line_total = qty * unit_price
        extra_items.append({
            "line_key": (ln.get("line_key") or ln.get("line_id") or ln.get("id") or ""),
            "title": ln.get("title") or ln.get("item_name") or "آیتم اضافی",
            "qty": qty,
            "unit_price": unit_price,
            "base_total": base_line_total,
            "weight_kg": _safe_float(ln.get("weight_kg", 0.0), 0.0),
        })

    margin_json = _normalize_margin_payload(archive.margin_json or {})

    return {
        "base_total": base_total,
        "weight_total": weight_total,
        "extra_items": extra_items,
        "margin_json": margin_json,
        "market_diff": _safe_float(archive.market_diff, 0.0),
        "dollar_rate": _safe_float(archive.dollar_rate, 0.0),
        "weight_obligation": _safe_float(archive.weight_obligation, 0.0),
        "weight_obligation_markup": _safe_float(archive.weight_obligation_markup, 0.0),
        "invoice_total": _safe_float(archive.invoice_total, 0.0),
    }


def _recompute_bom_prices(archive: CustomProductArchive, supervisor_id: int) -> None:
    st = _get_or_create_settings(supervisor_id)
    bom = archive.bom_json or []
    if not isinstance(bom, list) or not bom:
        return

    result = compute_pricing(
        bom_lines=bom,
        settings=st,
        include_galvanize=False,
        overhead_percent=0.0,
    )
    totals = result.get("totals") or {}
    computed = result.get("computed_lines") or []
    computed_map = {}
    for ln in computed:
        if not isinstance(ln, dict):
            continue
        lk = str(ln.get("line_key") or ln.get("line_id") or ln.get("id") or "")
        if lk:
            computed_map[lk] = ln

    changed = False
    for ln in bom:
        if not isinstance(ln, dict):
            continue
        lk = str(ln.get("line_key") or ln.get("line_id") or ln.get("id") or "")
        comp = computed_map.get(lk)
        if not comp:
            continue
        if comp.get("unit_price") is not None:
            ln["unit_price"] = float(comp.get("unit_price") or 0.0)
            changed = True
        if comp.get("weight_kg") is not None:
            ln["weight_kg"] = float(comp.get("weight_kg") or 0.0)
            changed = True

    if changed:
        archive.bom_json = bom
    if totals.get("grand_total") is not None:
        archive.final_price = float(totals.get("grand_total") or 0.0)


@supervisor_pricing_bp.post("/bom/approve_confirm")
def bom_approve_confirm():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return jsonify({"ok": False, "error": "unauthorized"}), 403

    data = request.get_json(silent=True) or {}
    archive_id = data.get("archive_id") or data.get("product_id")
    try:
        archive_id = int(archive_id)
    except Exception:
        return jsonify({"ok": False, "error": "invalid_archive_id"}), 400

    arch = db.session.get(CustomProductArchive, archive_id)
    if not arch:
        return jsonify({"ok": False, "error": "not_found"}), 404

    arch.status = "bom_approved"
    arch.supervisor_id = getattr(current_user, "id", None)
    db.session.add(arch)
    db.session.commit()

    return jsonify({
        "ok": True,
        "archive_id": arch.id,
        "product_name": arch.product_name,
        "product_desc": arch.product_desc or "",
        "final_price": float(arch.final_price or 0.0),
        "approved_at": arch.created_at.strftime("%Y-%m-%d %H:%M") if arch.created_at else "",
        "next_url": url_for("supervisor.supervisor_pricing.customer_pricing", archive_id=arch.id),
    })


@supervisor_pricing_bp.get("/pricing/<int:archive_id>")
def customer_pricing(archive_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    arch = db.session.get(CustomProductArchive, archive_id)
    if not arch:
        flash("آرشیو یافت نشد.", "danger")
        return redirect(url_for("supervisor.dashboard"))

    ctx = _build_pricing_context(arch, getattr(current_user, "id", 0) or 0)

    try:
        customer_names = [str(n[0]).strip() for n in db.session.query(CustomerOrder.customer_name).distinct().all() if n and n[0]]
    except Exception:
        customer_names = []

    return render_template(
        "supervisor/customer_pricing.html",
        archive=arch,
        base_total=ctx["base_total"],
        weight_total=ctx["weight_total"],
        extra_items=ctx["extra_items"],
        margin_json=ctx["margin_json"],
        market_diff=ctx["market_diff"],
        dollar_rate=ctx["dollar_rate"],
        customer_names=customer_names,
    )


@supervisor_pricing_bp.post("/pricing/<int:archive_id>/submit")
def pricing_submit(archive_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    arch = db.session.get(CustomProductArchive, archive_id)
    if not arch:
        return jsonify({"ok": False, "error": "not_found"}), 404

    payload = request.get_json(silent=True) or {}
    margin_mode = payload.get("margin_mode")
    margin_json = _normalize_margin_payload(payload.get("margin_json") or {}, margin_mode)
    market_diff = _safe_float(payload.get("market_diff"), 0.0)
    dollar_rate = _safe_float(payload.get("dollar_rate"), 0.0)

    ctx = _build_pricing_context(arch, getattr(current_user, "id", 0) or 0)
    pricing = apply_supervisor_margins(
        base_total=ctx["base_total"],
        extra_items=ctx["extra_items"],
        margin_dict=margin_json,
        weight_total=ctx["weight_total"],
        market_diff=market_diff,
        dollar_rate=dollar_rate,
    )

    arch.margin_json = margin_json
    arch.market_diff = market_diff
    arch.dollar_rate = dollar_rate
    arch.weight_obligation = pricing.get("weight_obligation", 0.0)
    arch.weight_obligation_markup = pricing.get("weight_obligation_markup", 0.0)
    arch.invoice_total = pricing.get("invoice_total", 0.0)
    arch.profit_total = pricing.get("profit_total", 0.0)
    arch.status = "priced"
    db.session.add(arch)
    db.session.commit()

    return jsonify({"ok": True, "pricing": pricing})


@supervisor_pricing_bp.post("/pricing/<int:archive_id>/finalize")
def pricing_finalize(archive_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    arch = db.session.get(CustomProductArchive, archive_id)
    if not arch:
        flash("آرشیو یافت نشد.", "danger")
        return redirect(url_for("supervisor.dashboard"))

    customer_name = _normalize_customer_name(request.form.get("customer_name") or "")
    if not customer_name:
        flash("نام مشتری الزامی است.", "warning")
        return redirect(url_for("supervisor.supervisor_pricing.customer_pricing", archive_id=archive_id))

    margin_json_raw = request.form.get("margin_json") or "{}"
    margin_mode = request.form.get("margin_mode")
    try:
        margin_json = _normalize_margin_payload(json.loads(margin_json_raw), margin_mode)
    except Exception:
        margin_json = _normalize_margin_payload({}, margin_mode)

    market_diff = _safe_float(request.form.get("market_diff"), 0.0)
    dollar_rate = _safe_float(request.form.get("dollar_rate"), 0.0)

    ctx = _build_pricing_context(arch, getattr(current_user, "id", 0) or 0)
    pricing = apply_supervisor_margins(
        base_total=ctx["base_total"],
        extra_items=ctx["extra_items"],
        margin_dict=margin_json,
        weight_total=ctx["weight_total"],
        market_diff=market_diff,
        dollar_rate=dollar_rate,
    )

    sup_id = getattr(current_user, "id", None)
    if not sup_id:
        flash("شناسه سوپروایزر نامعتبر است.", "danger")
        return redirect(url_for("supervisor.supervisor_pricing.customer_pricing", archive_id=archive_id))

    arch.customer_name = customer_name
    arch.supervisor_id = sup_id
    arch.margin_json = margin_json
    arch.market_diff = market_diff
    arch.dollar_rate = dollar_rate
    arch.weight_obligation = pricing.get("weight_obligation", 0.0)
    arch.weight_obligation_markup = pricing.get("weight_obligation_markup", 0.0)
    arch.invoice_total = pricing.get("invoice_total", 0.0)
    arch.profit_total = pricing.get("profit_total", 0.0)
    arch.status = "invoiced"
    db.session.add(arch)
    db.session.commit()

    # sync into archive + log order
    sync_supervisor_changes_to_user_archive(
        arch.id,
        customer_name=customer_name,
        supervisor_id=arch.supervisor_id,
        margin_json=margin_json,
        profit_total=pricing.get("profit_total", 0.0),
        weight_obligation=pricing.get("weight_obligation", 0.0),
        weight_obligation_markup=pricing.get("weight_obligation_markup", 0.0),
        market_diff=market_diff,
        dollar_rate=dollar_rate,
        invoice_total=pricing.get("invoice_total", 0.0),
    )

    snapshot = {
        "product": {
            "id": arch.id,
            "product_code": arch.product_code,
            "product_name": arch.product_name,
            "product_desc": arch.product_desc or "",
            "group_slug": arch.group_slug,
            "subcategory_slug": arch.subcategory_slug,
        },
        "bom_json": arch.bom_json or [],
        "pricing": {
            "margin_json": margin_json,
            "market_diff": market_diff,
            "dollar_rate": dollar_rate,
            "weight_total": ctx.get("weight_total", 0.0),
            "base_total": ctx.get("base_total", 0.0),
            "extra_items": ctx.get("extra_items", []),
            "invoice_total": pricing.get("invoice_total", 0.0),
            "profit_total": pricing.get("profit_total", 0.0),
            "weight_obligation": pricing.get("weight_obligation", 0.0),
            "weight_obligation_markup": pricing.get("weight_obligation_markup", 0.0),
        },
    }

    order = CustomerOrder(
        archive_id=arch.id,
        customer_name=customer_name,
        supervisor_id=sup_id,
        order_status="invoiced",
        snapshot_json=snapshot,
    )
    db.session.add(order)
    db.session.commit()

    flash("سفارش مشتری ذخیره شد.", "success")
    return redirect(url_for("supervisor.supervisor_pricing.customer_order_view", order_id=order.id))


@supervisor_pricing_bp.get("/customers")
def customers_list():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    orders = CustomerOrder.query.order_by(CustomerOrder.created_at.desc()).all()
    grouped: Dict[str, List[CustomerOrder]] = {}
    for o in orders:
        grouped.setdefault(o.customer_name, []).append(o)

    return render_template("supervisor/customers_list.html", grouped=grouped)


@supervisor_pricing_bp.get("/customer-order/<int:order_id>")
def customer_order_detail(order_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    return redirect(url_for("supervisor.supervisor_pricing.customer_order_view", order_id=order_id))


@supervisor_pricing_bp.post("/customer-order/<int:order_id>/discount")
def customer_order_discount(order_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    order = db.session.get(CustomerOrder, order_id)
    if not order:
        flash("سفارش یافت نشد.", "danger")
        return redirect(url_for("supervisor.supervisor_pricing.customers_list"))

    archive = db.session.get(CustomProductArchive, order.archive_id)
    source_snapshot = order.snapshot_json if isinstance(order.snapshot_json, dict) else {}
    snapshot = json.loads(json.dumps(source_snapshot, ensure_ascii=False))
    pricing = snapshot.get("pricing") if isinstance(snapshot.get("pricing"), dict) else {}

    invoice_total = _safe_float(pricing.get("invoice_total"), _safe_float(getattr(archive, "invoice_total", 0.0), 0.0))
    previous_discount = pricing.get("discount") if isinstance(pricing.get("discount"), dict) else {}
    previous_percent = _parse_percent(previous_discount.get("percent"), 0.0)
    discount_percent = _parse_percent(request.form.get("discount_percent"), previous_percent)

    discount_amount = max(0.0, invoice_total * (discount_percent / 100.0))
    final_after_discount = max(0.0, invoice_total - discount_amount)

    pricing["discount"] = {
        "percent": float(discount_percent),
        "amount": float(discount_amount),
        "final_after_discount": float(final_after_discount),
        "applied_at": now_utc_plus_0330().isoformat(),
        "updated_by_supervisor_id": int(getattr(current_user, "id", 0) or 0),
    }
    snapshot["pricing"] = pricing
    order.snapshot_json = snapshot
    db.session.add(order)
    db.session.commit()

    flash("تخفیف سفارش ذخیره شد.", "success")
    return redirect(url_for("supervisor.supervisor_pricing.customer_order_view", order_id=order.id))


@supervisor_pricing_bp.get("/customer-order/<int:order_id>/view")
def customer_order_view(order_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    order = db.session.get(CustomerOrder, order_id)
    if not order:
        flash("سفارش یافت نشد.", "danger")
        return redirect(url_for("supervisor.supervisor_pricing.customers_list"))

    archive = db.session.get(CustomProductArchive, order.archive_id)

    snapshot = order.snapshot_json if isinstance(order.snapshot_json, dict) else {}
    product = snapshot.get("product") or {}
    bom_json = snapshot.get("bom_json") or (archive.bom_json if archive else [])
    pricing_info = snapshot.get("pricing") or {}
    if not isinstance(pricing_info, dict):
        pricing_info = {}

    invoice_total = _safe_float(pricing_info.get("invoice_total"), _safe_float(getattr(archive, "invoice_total", 0.0), 0.0))
    discount_info = pricing_info.get("discount") if isinstance(pricing_info.get("discount"), dict) else {}
    discount_percent = _parse_percent(discount_info.get("percent"), 0.0)
    discount_amount = _safe_float(discount_info.get("amount"), invoice_total * (discount_percent / 100.0))
    final_after_discount = _safe_float(discount_info.get("final_after_discount"), max(0.0, invoice_total - discount_amount))
    discount_applied_at_raw = str(discount_info.get("applied_at") or "").strip()
    discount_applied_at = ""
    if discount_applied_at_raw:
        try:
            discount_applied_at_dt = datetime.fromisoformat(discount_applied_at_raw)
            discount_applied_at = to_jalali_str(discount_applied_at_dt, "%Y-%m-%d %H:%M:%S")
        except Exception:
            discount_applied_at = discount_applied_at_raw

    archived_product = {
        "id": product.get("id") or (archive.id if archive else None),
        "product_name": product.get("product_name") or (archive.product_name if archive else ""),
        "product_desc": product.get("product_desc") or (archive.product_desc if archive else ""),
        "product_code": product.get("product_code") or (archive.product_code if archive else ""),
        "bom_json": bom_json,
        "primary_image_base64": None,
        "primary_image_mime": "image/jpeg",
        "primary_image_filename": "",
        "group_slug": product.get("group_slug") or (archive.group_slug if archive else ""),
        "subcategory_slug": product.get("subcategory_slug") or (archive.subcategory_slug if archive else ""),
    }

    try:
        import base64
        if archive and archive.primary_image_data:
            archived_product["primary_image_base64"] = base64.b64encode(archive.primary_image_data).decode("utf-8")
            archived_product["primary_image_mime"] = archive.primary_image_mime
            archived_product["primary_image_filename"] = archive.primary_image_filename
    except Exception:
        pass

    product_id = archived_product.get("product_code") or f"ORDER-{order.id}"

    return render_template(
        "user/custom_product.html",
        group=None,
        subcategories=[],
        admin_datasets=[],
        product_id=product_id,
        archived_product=archived_product,
        readonly_mode=True,
        readonly_pricing=pricing_info,
        readonly_order_id=order.id,
        readonly_customer_name=order.customer_name,
        readonly_invoice_total=invoice_total,
        readonly_discount_percent=discount_percent,
        readonly_discount_amount=discount_amount,
        readonly_final_after_discount=final_after_discount,
        readonly_discount_applied_at=discount_applied_at,
        settings_owner_uid=(int(archive.created_by_user_id) if (archive and archive.created_by_user_id) else None),
    )


@supervisor_pricing_bp.get("/customer-order/<int:order_id>/reuse")
def customer_order_reuse(order_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    order = db.session.get(CustomerOrder, order_id)
    if not order:
        flash("سفارش یافت نشد.", "danger")
        return redirect(url_for("supervisor.supervisor_pricing.customers_list"))

    archive = db.session.get(CustomProductArchive, order.archive_id)
    if not archive:
        flash("آرشیو یافت نشد.", "danger")
        return redirect(url_for("supervisor.supervisor_pricing.customers_list"))

    _recompute_bom_prices(archive, getattr(current_user, "id", 0) or 0)
    archive.reuse_count = int(archive.reuse_count or 0) + 1
    db.session.add(archive)
    db.session.commit()

    return redirect(url_for("supervisor.supervisor_pricing.customer_pricing", archive_id=archive.id))
