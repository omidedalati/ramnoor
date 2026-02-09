# user/archive_routes.py
# -*- coding: utf-8 -*-
"""
Routes برای ارشیو و درفت محصولات
"""
from __future__ import annotations

import base64
from typing import Optional

from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash
from flask_login import current_user

from core.archive_service import (
    archive_product,
    get_archive_by_group,
    get_archive_by_group_and_subcat,
    get_archive_item,
    delete_archive_item,
    create_draft,
    get_draft,
    get_my_drafts,
    update_draft,
    delete_draft,
    recompute_archives_for_dataset_update,
)
from core.ready_product_service import get_ready_products_in_group, get_ready_product

archive_bp = Blueprint("archive", __name__)


def _is_logged_in() -> bool:
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            return True
    except Exception:
        pass
    return False


def _attach_primary_image_base64(item) -> None:
    raw = getattr(item, "primary_image_data", None)
    if not raw:
        setattr(item, "primary_image_base64", None)
        return
    try:
        if isinstance(raw, (bytes, bytearray, memoryview)):
            b = bytes(raw)
            setattr(item, "primary_image_base64", base64.b64encode(b).decode("utf-8"))
            return
        if isinstance(raw, str):
            # already encoded somewhere upstream
            setattr(item, "primary_image_base64", raw)
            return
    except Exception:
        pass
    setattr(item, "primary_image_base64", None)


# ================================
# Archive Routes
# ================================

@archive_bp.route("/group/<group_slug>")
def archive_group(group_slug: str):
    """
    نمایش ارشیو یک گروه
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    q = request.args.get('q', '').strip()
    items = get_archive_by_group(group_slug, limit=100)

    # Optional simple search filtering (by name or code)
    if q:
        ql = q.lower()
        items = [it for it in items if (getattr(it, 'product_name', '') or '').lower().find(ql) != -1 or (getattr(it, 'product_code', '') or '').lower().find(ql) != -1]

    # Prepare transient base64 images for template without mutating ORM blob field
    for item in items:
        _attach_primary_image_base64(item)
    
    return render_template(
        "user/archive_group.html",
        group_slug=group_slug,
        items=items,
        q=q,
    )


@archive_bp.route("/group/<group_slug>/sub/<subcategory_slug>")
def archive_subcat(group_slug: str, subcategory_slug: str):
    """
    نمایش ارشیو زیرمجموعه
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    q = request.args.get('q', '').strip()
    items = get_archive_by_group_and_subcat(group_slug, subcategory_slug, limit=100)

    # Optional search filtering
    if q:
        ql = q.lower()
        items = [it for it in items if (getattr(it, 'product_name', '') or '').lower().find(ql) != -1 or (getattr(it, 'product_code', '') or '').lower().find(ql) != -1]

    # Prepare transient base64 images for template without mutating ORM blob field
    for item in items:
        _attach_primary_image_base64(item)
    
    return render_template(
        "user/archive_subcat.html",
        group_slug=group_slug,
        subcategory_slug=subcategory_slug,
        items=items,
        q=q,
    )


@archive_bp.route("/item/<int:archive_id>")
def archive_item_detail(archive_id: int):
    """
    نمایش جزئیات یک محصول ارشیو شده
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    item = get_archive_item(archive_id)
    if not item:
        flash("آیتم ارشیو یافت نشد.", "danger")
        return redirect(url_for("user.dashboard"))

    # Prepare transient base64 image for template without mutating ORM blob field
    _attach_primary_image_base64(item)

    # نمایش BOM
    bom_json = item.bom_json or {}
    return render_template(
        "user/archive_item_detail.html",
        item=item,
        bom_json=bom_json,
    )


@archive_bp.route("/item/<int:archive_id>/delete", methods=["POST"])
def archive_item_delete(archive_id: int):
    """
    حذف آیتم ارشیو
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    if delete_archive_item(archive_id):
        return jsonify({"ok": True, "message": "حذف شد"})
    return jsonify({"ok": False, "error": "delete_failed"}), 500


@archive_bp.route("/customize/<int:archive_id>")
def customize_product(archive_id: int):
    """
    بارگذاری محصول ارشیو شده برای سفارشی‌سازی و ذخیره دوباره
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    item = get_archive_item(archive_id)
    if not item:
        flash("محصول ارشیو یافت نشد.", "danger")
        return redirect(url_for("user.dashboard"))

    # Redirect to custom_product page with pre-filled data
    # The custom_product template will load BOM from archive
    return redirect(url_for(
        "user.custom_product",
        group_slug=item.group_slug,
        archive_id=archive_id
    ))


# ================================
# Draft Routes
# ================================

@archive_bp.route("/drafts")
def my_drafts():
    """
    لیست درفت‌های کاربر
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    drafts = get_my_drafts(limit=50)
    return render_template("user/my_drafts.html", drafts=drafts)


@archive_bp.route("/draft/<int:draft_id>")
def edit_draft(draft_id: int):
    """
    بازگشت به درفت برای ادامه کار
    """
    if not _is_logged_in():
        return redirect(url_for("login"))

    draft = get_draft(draft_id)
    if not draft:
        flash("درفت یافت نشد.", "danger")
        return redirect(url_for("archive.my_drafts"))

    # TODO: رندر صفحه custom_product با درفت بارگذاری شده
    # برای اکنون رندر تمپلیت جداگانه
    return render_template(
        "user/edit_draft.html",
        draft=draft,
        bom_json=draft.bom_json or {},
    )


@archive_bp.route("/draft/<int:draft_id>/delete", methods=["POST"])
def delete_draft_route(draft_id: int):
    """
    حذف درفت
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    if delete_draft(draft_id):
        return jsonify({"ok": True, "message": "درفت حذف شد"})
    return jsonify({"ok": False, "error": "delete_failed"}), 500


# ================================
# API Routes
# ================================

@archive_bp.route("/api/bom/<int:archive_id>")
def api_get_bom(archive_id: int):
    """
    API برای دریافت BOM محصول ارشیو شده برای دانلود Excel
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    item = get_archive_item(archive_id)
    if not item:
        return jsonify({"ok": False, "error": "not_found"}), 404

    bom_json = item.bom_json or []
    return jsonify({
        "ok": True,
        "bom": bom_json,
        "product_name": item.product_name,
        "product_code": item.product_code
    })


@archive_bp.route("/api/drafts", methods=["GET"])
def api_list_drafts():
    """
    API برای دریافت لیست درفت‌های کاربر
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    drafts = get_my_drafts(limit=50)
    return jsonify({
        "ok": True,
        "drafts": [
            {
                "id": d.id,
                "name": d.draft_name,
                "desc": d.draft_desc or "",
                "group_slug": d.group_slug,
                "subcategory_slug": d.subcategory_slug,
                "created_at": d.created_at.strftime("%Y-%m-%d %H:%M") if d.created_at else "",
            }
            for d in drafts
        ],
        "count": len(drafts)
    })


@archive_bp.route("/api/draft/<int:draft_id>/load", methods=["GET"])
def api_load_draft(draft_id: int):
    """
    API برای بارگذاری داده‌های درفت برای ادامه کار
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    draft = get_draft(draft_id)
    if not draft:
        return jsonify({"ok": False, "error": "not_found"}), 404

    return jsonify({
        "ok": True,
        "draft": {
            "id": draft.id,
            "name": draft.draft_name,
            "desc": draft.draft_desc or "",
            "bom_json": draft.bom_json or [],
            "overhead_percent": draft.overhead_percent or 0,
            "include_galvanize": draft.include_galvanize or False,
            "group_slug": draft.group_slug,
            "subcategory_slug": draft.subcategory_slug,
        }
    })


@archive_bp.route("/api/draft", methods=["POST"])
def api_create_draft():
    """
    API برای ایجاد درفت
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    data = request.get_json() or {}

    draft_name = (data.get("draft_name") or "").strip()
    draft_desc = (data.get("draft_desc") or "").strip()
    bom_json = data.get("bom_json") or []
    overhead_percent = float(data.get("overhead_percent") or 0)
    include_galvanize = bool(data.get("include_galvanize"))

    if not draft_name:
        return jsonify({"ok": False, "error": "name_required"}), 400

    try:
        draft = create_draft(
            draft_name=draft_name,
            draft_desc=draft_desc,
            group_slug=data.get("group_slug"),
            subcategory_slug=data.get("subcategory_slug"),
            bom_json=bom_json,
            overhead_percent=overhead_percent,
            include_galvanize=include_galvanize,
        )
        return jsonify({"ok": True, "draft_id": draft.id})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@archive_bp.route("/api/draft/<int:draft_id>/delete", methods=["POST"])
def api_delete_draft(draft_id: int):
    """
    API برای حذف درفت
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    if delete_draft(draft_id):
        return jsonify({"ok": True, "message": "درفت حذف شد"})
    return jsonify({"ok": False, "error": "delete_failed"}), 500


@archive_bp.route("/api/group/<group_slug>/refresh", methods=["POST"])
def api_refresh_group(group_slug: str):
    """
    Recompute prices for all archive items in a group
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    try:
        from core.custom_product_pricing import compute_pricing
        from core.models import CustomProductSettings
        from core.common import to_str
        from core.archive_service import sync_additional_items_in_bom
        from core.archive_service import sync_additional_items_in_bom
    except Exception:
        return jsonify({"ok": False, "error": "server_missing_dependency"}), 500

    items = get_archive_by_group(group_slug, limit=1000)
    updated_items = []
    updated_count = 0
    errors = []

    for arch in items:
        try:
            bom = arch.bom_json or []
            if not isinstance(bom, list) or not bom:
                continue

            # Determine settings (prefer archive creator's settings if available)
            st = None
            try:
                if arch.created_by_user_id:
                    st = CustomProductSettings.query.filter_by(user_id=arch.created_by_user_id).first()
            except Exception:
                st = None
            if not st:
                st = CustomProductSettings()

            overhead_percent = 0.0
            try:
                for ln in bom:
                    if isinstance(ln, dict) and (ln.get("line_kind") == "overhead" or ln.get("line_kind") == "سربار"):
                        overhead_percent = float(ln.get("qty") or 0.0)
                        break
            except Exception:
                overhead_percent = 0.0

            sync_additional_items_in_bom(bom)
            result = compute_pricing(bom_lines=bom, settings=st, include_galvanize=False, overhead_percent=overhead_percent)
            new_price = result.get("totals", {}).get("grand_total") or 0
            new_weight = result.get("totals", {}).get("total_weight_kg") or 0.0

            computed_map = {to_str(ln.get("line_key") or ""): ln for ln in (result.get("computed_lines") or [])}

            changed = False
            def _s(v):
                try:
                    return str(v) if v is not None else ""
                except Exception:
                    return ""

            for ln in bom:
                if not isinstance(ln, dict):
                    continue
                lk = _s(ln.get("line_key") or ln.get("line_id") or ln.get("id"))
                if lk and lk in computed_map:
                    comp = computed_map[lk]
                    up = comp.get("unit_price")
                    if up is not None and float(up) != float(ln.get("unit_price") or 0.0):
                        ln["unit_price"] = float(up)
                        changed = True
                    w = comp.get("weight_kg")
                    if w is not None and float(w) != float(ln.get("weight_kg") or 0.0):
                        ln["weight_kg"] = float(w)
                        changed = True

            if changed or float(arch.final_price or 0.0) != float(new_price or 0.0) or float(arch.total_weight_kg or 0.0) != float(new_weight or 0.0):
                old_price = float(arch.final_price or 0.0)
                ok = False
                try:
                    ok = update_archive_bom_safely(arch.id, bom, new_price, attempts=3, total_weight_kg=new_weight)
                except Exception:
                    ok = False
                if not ok:
                    errors.append({"id": arch.id, "error": "db_commit_failed"})
                    continue

                updated_count += 1
                updated_items.append({"id": arch.id, "old_price": old_price, "new_price": float(new_price or 0.0)})

        except Exception as e:
            errors.append({"id": arch.id, "error": str(e)})
            continue

    return jsonify({"ok": True, "updated_count": updated_count, "updated_items": updated_items, "errors": errors})


@archive_bp.route("/api/archive", methods=["POST"])
def api_archive_product():
    """
    API برای ذخیره محصول در ارشیو
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    data = request.get_json() or {}

    product_code = (data.get("product_code") or "").strip()
    product_name = (data.get("product_name") or "").strip()
    product_desc = (data.get("product_desc") or "").strip()
    group_slug = data.get("group_slug")
    subcategory_slug = data.get("subcategory_slug")
    bom_json = data.get("bom_json") or []
    final_price = float(data.get("final_price") or 0)
    total_weight_kg = float(data.get("total_weight_kg") or 0) or None

    primary_image_data = None
    primary_image_filename = ""
    primary_image_mime = "image/jpeg"

    # اگر عکس base64 ارسال شد
    if data.get("primary_image_base64"):
        try:
            img_b64 = data.get("primary_image_base64")
            primary_image_data = base64.b64decode(img_b64)
            primary_image_filename = data.get("primary_image_filename") or "image.jpg"
            primary_image_mime = data.get("primary_image_mime") or "image/jpeg"
        except Exception:
            pass

    if not product_code or not product_name:
        return jsonify({"ok": False, "error": "code_name_required"}), 400

    try:
        archive = archive_product(
            product_id=None,
            product_code=product_code,
            product_name=product_name,
            product_desc=product_desc,
            group_slug=group_slug,
            subcategory_slug=subcategory_slug,
            primary_image_data=primary_image_data,
            primary_image_filename=primary_image_filename,
            primary_image_mime=primary_image_mime,
            bom_json=bom_json,
            final_price=final_price,
            total_weight_kg=total_weight_kg,
        )
        return jsonify({"ok": True, "archive_id": archive.id})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ================================
# Ready Products Routes
# ================================

@archive_bp.route("/ready-products/<group_slug>")
def ready_products(group_slug: str):
    """
    لیست محصولات آماده در یک گروه
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    products = get_ready_products_in_group(group_slug)
    return jsonify({
        "ok": True,
        "products": [
            {
                "code": p["code"],
                "name": p["name"],
                "price": p["price"],
                "unit": p["unit"],
                "image_base64": base64.b64encode(p["image_data"]).decode("utf-8") if p["image_data"] else None,
            }
            for p in products
        ]
    })


@archive_bp.route("/ready-product/<group_slug>/<product_code>")
def ready_product_detail(group_slug: str, product_code: str):
    """
    جزئیات یک محصول آماده
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    product = get_ready_product(group_slug, product_code)
    if not product:
        return jsonify({"ok": False, "error": "not_found"}), 404

    return jsonify({
        "ok": True,
        "product": {
            "code": product["code"],
            "name": product["name"],
            "price": product["price"],
            "unit": product["unit"],
            "description": product["description"],
            "image_base64": base64.b64encode(product["image_data"]).decode("utf-8") if product["image_data"] else None,
        }
    })


# ================================
# Archive Refresh & Edit APIs
# ================================

@archive_bp.route("/api/archive/<int:archive_id>/refresh", methods=["POST"])
def api_refresh_archive_prices(archive_id: int):
    """
    بروزرسانی قیمت‌های ارشیو محصول.
    دوباره محاسبه BOM بر اساس قیمت‌های فعلی مواد.
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    item = get_archive_item(archive_id)
    if not item:
        return jsonify({"ok": False, "error": "not_found"}), 404

    try:
        from core.custom_product_pricing import compute_pricing
        from core.models import CustomProductSettings
        from core.common import to_str

        # دریافت تنظیمات کاربر یا استفاده از پیش‌فرض
        settings = None
        try:
            if item.created_by_user_id:
                settings = CustomProductSettings.query.filter_by(
                    user_id=item.created_by_user_id
                ).first()
        except Exception:
            pass
        if not settings:
            settings = CustomProductSettings()

        # BOM و تنظیمات
        bom = item.bom_json or []
        overhead_percent = 0.0
        
        # استخراج درصد سربار از BOM (اگر وجود داشته باشد)
        try:
            for ln in bom:
                if isinstance(ln, dict) and (ln.get("line_kind") == "overhead" or ln.get("line_kind") == "سربار"):
                    overhead_percent = float(ln.get("qty") or 0.0)
                    break
        except Exception:
            pass

        # محاسبه مجدد قیمت‌ها
        sync_additional_items_in_bom(bom)
        result = compute_pricing(
            bom_lines=bom,
            settings=settings,
            include_galvanize=False,
            overhead_percent=overhead_percent
        )
        
        new_price = result.get("totals", {}).get("grand_total") or 0.0
        new_weight = result.get("totals", {}).get("total_weight_kg") or 0.0

        # بروزرسانی BOM lines با قیمت‌های محاسبه شده
        computed_map = {
            to_str(ln.get("line_key") or ""): ln
            for ln in (result.get("computed_lines") or [])
        }

        def _s(v):
            try:
                return str(v) if v is not None else ""
            except Exception:
                return ""

        changed = False
        for ln in bom:
            if not isinstance(ln, dict):
                continue
            lk = _s(ln.get("line_key") or ln.get("line_id") or ln.get("id"))
            if lk and lk in computed_map:
                comp = computed_map[lk]
                up = comp.get("unit_price")
                if up is not None and float(up) != float(ln.get("unit_price") or 0.0):
                    ln["unit_price"] = float(up)
                    changed = True
                w = comp.get("weight_kg")
                if w is not None and float(w) != float(ln.get("weight_kg") or 0.0):
                    ln["weight_kg"] = float(w)
                    changed = True

        # ذخیره تغییرات
        if changed or float(item.final_price or 0.0) != float(new_price or 0.0) or float(item.total_weight_kg or 0.0) != float(new_weight or 0.0):
            from core.db import db
            item.bom_json = bom
            old_price = item.final_price
            item.final_price = float(new_price or 0.0)
            item.total_weight_kg = float(new_weight or 0.0)
            db.session.add(item)
            db.session.commit()
            
            return jsonify({
                "ok": True,
                "message": "قیمت‌ها بروزرسانی شدند",
                "old_price": float(old_price or 0.0),
                "new_price": float(new_price or 0.0),
                "bom": bom
            })
        else:
            return jsonify({
                "ok": True,
                "message": "قیمت‌ها بدون تغییر هستند",
                "price": float(new_price or 0.0),
                "bom": bom
            })

    except Exception as e:
        import traceback
        import uuid
        from core.common import now_utc_plus_0330
        import os

        tb = traceback.format_exc()
        err_id = str(uuid.uuid4())[:8]
        # Write traceback to a project log file for investigation
        try:
            log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'logs')
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, 'archive_errors.log')
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"{now_utc_plus_0330().isoformat()} {err_id} archive_id={archive_id}\n{tb}\n\n")
        except Exception:
            pass

        return jsonify({"ok": False, "error": "server_error", "error_id": err_id}), 500


@archive_bp.route("/api/archive/<int:archive_id>/edit", methods=["POST"])
def api_edit_archive_product(archive_id: int):
    """
    ویرایش محصول از ارشیو و ذخیره.
    
    payload: {
        "product_name": "نام جدید",
        "product_code": "کد جدید",
        "product_desc": "توضیح",
        "bom_json": [...],
        "final_price": 1000,
        "total_weight_kg": 50,
        "action": "replace" | "new"  // replace: جایگزین موجود، new: محصول جدید
    }
    """
    if not _is_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    item = get_archive_item(archive_id)
    if not item:
        return jsonify({"ok": False, "error": "not_found"}), 404

    data = request.get_json() or {}

    product_name = (data.get("product_name") or "").strip()
    product_code = (data.get("product_code") or "").strip()
    product_desc = (data.get("product_desc") or "").strip()
    bom_json = data.get("bom_json") or []
    final_price = float(data.get("final_price") or 0)
    total_weight_kg = float(data.get("total_weight_kg") or 0) or None
    action = (data.get("action") or "").strip().lower()

    if not product_name or not product_code:
        return jsonify({"ok": False, "error": "name_code_required"}), 400

    if action not in ["replace", "new"]:
        return jsonify({"ok": False, "error": "invalid_action"}), 400

    try:
        from core.db import db

        # اگر replace، کد جدید با کد قدیم یکسان باشد
        if action == "replace":
            if product_code != item.product_code:
                return jsonify({
                    "ok": False,
                    "error": "code_mismatch",
                    "message": "برای جایگزین کردن، کد محصول باید یکسان بماند"
                }), 400

            # بروزرسانی آیتم موجود
            item.product_name = product_name
            item.product_desc = product_desc
            item.bom_json = bom_json
            item.final_price = final_price
            item.total_weight_kg = total_weight_kg
            db.session.add(item)
            db.session.commit()

            return jsonify({
                "ok": True,
                "message": "محصول بروزرسانی شد",
                "archive_id": item.id
            })

        # اگر new، محصول جدید ایجاد کن
        elif action == "new":
            # بررسی اینکه کد جدید قبلاً وجود دارد یا نه
            existing = get_archive_item(None)  # این کار نمی‌کند، بجای آن:
            from core.models import CustomProductArchive
            existing = CustomProductArchive.query.filter_by(
                product_code=product_code
            ).first()

            if existing and existing.id != archive_id:
                return jsonify({
                    "ok": False,
                    "error": "code_exists",
                    "message": f"کد محصول '{product_code}' قبلاً استفاده شده است"
                }), 409

            new_archive = archive_product(
                product_id=None,
                product_code=product_code,
                product_name=product_name,
                product_desc=product_desc,
                group_slug=item.group_slug,
                subcategory_slug=item.subcategory_slug,
                primary_image_data=item.primary_image_data,
                primary_image_filename=item.primary_image_filename,
                primary_image_mime=item.primary_image_mime,
                bom_json=bom_json,
                final_price=final_price,
                total_weight_kg=total_weight_kg,
            )

            return jsonify({
                "ok": True,
                "message": "محصول جدید ایجاد شد",
                "archive_id": new_archive.id
            })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500

# ================================
# API: Get archived products by group/category
# ================================
@archive_bp.route("/api/archived-products/<group_slug>", methods=["GET"])
def api_get_archived_products(group_slug: str):
    """
    Get archived products from a specific group/category
    Used for adding items from other categories to custom product BOM
    
    Query params:
    - subcategory_slug (optional): Filter by subcategory
    """
    try:
        from core.archive_service import get_archive_by_group, get_archive_by_group_and_subcat
        
        subcategory_slug = request.args.get("subcategory_slug")
        if subcategory_slug:
            items = get_archive_by_group_and_subcat(group_slug, subcategory_slug, limit=None)
        else:
            items = get_archive_by_group(group_slug, limit=None)
        
        result = []
        for item in items:
            result.append({
                "id": item.id,
                "product_code": item.product_code,
                "product_name": item.product_name,
                "product_desc": item.product_desc,
                "group_slug": item.group_slug,
                "subcategory_slug": item.subcategory_slug,
                "final_price": float(item.final_price or 0),
                "total_weight_kg": float(item.total_weight_kg or 0),
                "bom_json": item.bom_json or [],
            })
        
        return jsonify({
            "ok": True,
            "items": result,
            "count": len(result)
        })
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500
