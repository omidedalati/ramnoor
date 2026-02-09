# supervisor/archive_routes.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import base64
from flask import Blueprint, render_template, redirect, url_for, session, flash, request
from flask_login import current_user

from core.archive_service import get_archive_by_group, get_archive_item
from core.user_service import get_main_categories

supervisor_archive_bp = Blueprint("supervisor_archive", __name__)


def require_supervisor():
    if session.get("role") != "supervisor":
        return redirect(url_for("login"))
    return None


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


@supervisor_archive_bp.route("/archives")
def archives_home():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    categories = get_main_categories()
    return render_template("supervisor/archives_home.html", categories=categories)


@supervisor_archive_bp.route("/archives/<group_slug>")
def archives_group(group_slug: str):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    q = (request.args.get("q") or "").strip().lower()
    items = get_archive_by_group(group_slug, limit=200)

    if q:
        items = [it for it in items if (getattr(it, "product_name", "") or "").lower().find(q) != -1]

    for item in items:
        _attach_primary_image_base64(item)

    return render_template(
        "supervisor/archives_group.html",
        group_slug=group_slug,
        items=items,
        q=q,
    )


@supervisor_archive_bp.route("/archive/<int:archive_id>")
def archive_detail(archive_id: int):
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    item = get_archive_item(archive_id)
    if not item:
        flash("آیتم آرشیو یافت نشد.", "danger")
        return redirect(url_for("supervisor.supervisor_archive.archives_home"))

    _attach_primary_image_base64(item)

    return render_template("supervisor/archive_detail.html", item=item)
