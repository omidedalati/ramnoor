# admin/archive_routes.py
# -*- coding: utf-8 -*-
"""
مسیرهای مدیریت ارشیو محصولات برای ادمین
"""
from __future__ import annotations

import base64
import json
from typing import Optional

from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash
from flask_login import current_user

from core.archive_service import (
    get_archive_item,
    delete_archive_item,
)
from core.db import db
from core.models import CustomProductArchive

admin_archive_bp = Blueprint("admin_archive", __name__)

_DIGIT_MAP = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def _parse_decimal(raw, default: float = 0.0) -> float:
    s = "" if raw is None else str(raw)
    s = (
        s.translate(_DIGIT_MAP)
        .replace(",", "")
        .replace("٬", "")
        .replace("٫", ".")
        .strip()
    )
    if not s:
        return default
    try:
        return float(s)
    except Exception:
        return default


def _is_admin_logged_in() -> bool:
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            # Check if user has admin role
            role = getattr(current_user, "role", None)
            if role in ["admin", "app_admin", "project_control"]:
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
            setattr(item, "primary_image_base64", raw)
            return
    except Exception:
        pass
    setattr(item, "primary_image_base64", None)


# ================================
# Admin Archive Routes
# ================================

@admin_archive_bp.route("/list")
def archives_list():
    """
    لیست تمام محصولات ارشیو شده
    """
    if not _is_admin_logged_in():
        return redirect(url_for("login"))

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    group_filter = request.args.get("group", "", type=str).strip()
    subcat_filter = request.args.get("subcat", "", type=str).strip()
    q = request.args.get("q", "", type=str).strip()

    query = CustomProductArchive.query

    if group_filter:
        query = query.filter_by(group_slug=group_filter)

    if subcat_filter:
        query = query.filter_by(subcategory_slug=subcat_filter)

    if q:
        # search by product name or code
        from sqlalchemy import or_
        query = query.filter(
            or_(
                CustomProductArchive.product_name.ilike(f"%{q}%"),
                CustomProductArchive.product_code.ilike(f"%{q}%")
            )
        )

    paginated = query.order_by(CustomProductArchive.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    items = paginated.items

    # Prepare transient base64 image for template without mutating ORM blob field
    for item in items:
        _attach_primary_image_base64(item)

    return render_template(
        "admin/archives_list.html",
        items=items,
        pagination=paginated,
        group_filter=group_filter,
        subcat_filter=subcat_filter,
        q=q,
    )


@admin_archive_bp.route("/<int:archive_id>/view")
def archive_detail(archive_id: int):
    """
    مشاهده جزئیات محصول ارشیو شده
    """
    if not _is_admin_logged_in():
        return redirect(url_for("login"))

    item = get_archive_item(archive_id)
    if not item:
        flash("محصول ارشیو یافت نشد.", "danger")
        return redirect(url_for("admin_archive.archives_list"))

    # Prepare transient base64 image for template without mutating ORM blob field
    _attach_primary_image_base64(item)

    bom_json = item.bom_json or []

    return render_template(
        "admin/archive_detail.html",
        item=item,
        bom_json=bom_json,
    )


@admin_archive_bp.route("/<int:archive_id>/edit")
def archive_edit(archive_id: int):
    """
    صفحه ویرایش محصول ارشیو شده
    """
    if not _is_admin_logged_in():
        return redirect(url_for("login"))

    item = get_archive_item(archive_id)
    if not item:
        flash("محصول ارشیو یافت نشد.", "danger")
        return redirect(url_for("admin_archive.archives_list"))

    # Prepare transient base64 image for template without mutating ORM blob field
    _attach_primary_image_base64(item)

    bom_json = item.bom_json or []

    return render_template(
        "admin/archive_edit.html",
        item=item,
        bom_json=bom_json,
    )


@admin_archive_bp.route("/<int:archive_id>/update", methods=["POST"])
def archive_update(archive_id: int):
    """
    بروزرسانی محصول ارشیو شده
    Supports regular update (save) and "save as new" when form field `save_as_new` is set.
    """
    if not _is_admin_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    item = get_archive_item(archive_id)
    if not item:
        return jsonify({"ok": False, "error": "not_found"}), 404

    is_save_as_new = (request.form.get("save_as_new") or "").strip() == "1"

    try:
        # If save as new -> create a new archive record (but validate unique product_name)
        product_name = (request.form.get("product_name") or "").strip()
        product_code = (request.form.get("product_code") or "").strip()

        if is_save_as_new:
            if not product_name:
                return jsonify({"ok": False, "error": "name_required"}), 400

            # check uniqueness by product_name
            exists = CustomProductArchive.query.filter_by(product_name=product_name).first()
            if exists:
                return jsonify({"ok": False, "error": "duplicate_name"}), 400

            # prepare fields for new archive
            bom_json = None
            bom_json_str = request.form.get("bom_json", "").strip()
            if bom_json_str:
                try:
                    bom_json = json.loads(bom_json_str)
                except Exception:
                    bom_json = item.bom_json or []
            else:
                bom_json = item.bom_json or []

            # Image handling
            primary_image_data = item.primary_image_data
            primary_image_filename = item.primary_image_filename
            primary_image_mime = item.primary_image_mime
            if "primary_image" in request.files:
                file = request.files["primary_image"]
                if file and file.filename:
                    primary_image_data = file.read()
                    primary_image_filename = file.filename
                    primary_image_mime = file.content_type or "image/jpeg"

            # price and weight
            final_price = _parse_decimal(request.form.get("final_price"), float(item.final_price or 0))
            total_weight_kg = _parse_decimal(request.form.get("total_weight_kg"), float(item.total_weight_kg or 0)) or None

            # If product_code empty or would collide, generate unique code
            import uuid
            from core.common import now_utc_plus_0330
            if not product_code:
                timestamp_suffix = now_utc_plus_0330().strftime("%Y%m%d%H%M%S")
                product_code = f"ARCH-{timestamp_suffix[:8]}-{str(uuid.uuid4())[:8].upper()}"
            else:
                if CustomProductArchive.query.filter_by(product_code=product_code).first():
                    # generate suffix
                    product_code = f"{product_code}-{str(uuid.uuid4())[:6].upper()}"

            # Create new archive
            from core.archive_service import archive_product
            new_arch = archive_product(
                product_id=None,
                product_code=product_code,
                product_name=product_name,
                product_desc=(request.form.get("product_desc") or item.product_desc or "").strip(),
                group_slug=(request.form.get("group_slug") or item.group_slug),
                subcategory_slug=(request.form.get("subcategory_slug") or item.subcategory_slug),
                primary_image_data=primary_image_data,
                primary_image_filename=primary_image_filename or "",
                primary_image_mime=primary_image_mime or "image/jpeg",
                bom_json=bom_json,
                final_price=final_price,
                total_weight_kg=total_weight_kg,
            )
            return jsonify({"ok": True, "message": "created", "archive_id": new_arch.id})

        # Regular save (update existing)
        # Update basic fields
        item.product_name = product_name
        item.product_desc = (request.form.get("product_desc") or "").strip()
        item.product_code = product_code

        # Update pricing
        item.final_price = _parse_decimal(request.form.get("final_price"), 0.0)
        item.total_weight_kg = _parse_decimal(request.form.get("total_weight_kg"), 0.0) or None

        # Update category tracking
        item.group_slug = (request.form.get("group_slug") or "").strip() or item.group_slug
        item.subcategory_slug = (request.form.get("subcategory_slug") or "").strip() or None

        # Update BOM if provided
        bom_json_str = request.form.get("bom_json", "").strip()
        if bom_json_str:
            try:
                item.bom_json = json.loads(bom_json_str)
            except (json.JSONDecodeError, ValueError):
                pass

        # Handle image upload if provided
        if "primary_image" in request.files:
            file = request.files["primary_image"]
            if file and file.filename:
                item.primary_image_data = file.read()
                item.primary_image_filename = file.filename
                item.primary_image_mime = file.content_type or "image/jpeg"

        db.session.commit()
        return jsonify({"ok": True, "message": "محصول بروزرسانی شد"})

    except Exception as e:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(e)}), 500


@admin_archive_bp.route("/<int:archive_id>/delete", methods=["POST"])
def archive_delete(archive_id: int):
    """
    حذف محصول ارشیو شده
    """
    if not _is_admin_logged_in():
        return jsonify({"ok": False, "error": "auth_required"}), 401

    if delete_archive_item(archive_id):
        return jsonify({"ok": True, "message": "محصول حذف شد"})

    return jsonify({"ok": False, "error": "delete_failed"}), 500
