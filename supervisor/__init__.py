# supervisor/__init__.py
# -*- coding: utf-8 -*-
"""
سوپروایزر بلوپرینت
نقش سوپروایزر برای نظارت و مدیریت متوسط
"""

from datetime import datetime
from flask import Blueprint, render_template, session, redirect, url_for, jsonify, request
from flask_login import current_user

from core.common import now_utc_plus_0330
from core.supervisor import get_dashboard_summary
from core.models import CustomProductArchive
from supervisor.pricing_routes import supervisor_pricing_bp
from supervisor.archive_routes import supervisor_archive_bp

supervisor_bp = Blueprint("supervisor", __name__)
supervisor_bp.register_blueprint(supervisor_pricing_bp)
supervisor_bp.register_blueprint(supervisor_archive_bp)


# ================================
# Auth helpers
# ================================
def require_supervisor():
    """اگر نقش سوپروایزر نبود، بفرست به لاگین."""
    if session.get("role") != "supervisor":
        return redirect(url_for("login"))
    return None


# ================================
# صفحه اصلی داشبورد سوپروایزر
# ================================
@supervisor_bp.route("/")
def dashboard():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    return render_template(
        "supervisor/dashboard.html",
        username=current_user.username if current_user else "Unknown",
    )


# ================================
# صفحه گزارش‌ها
# ================================
@supervisor_bp.route("/reports")
def reports():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    return render_template("supervisor/reports.html")


# ================================
# صفحه مدیریت سفارش‌ها
# ================================
@supervisor_bp.route("/orders")
def orders():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    return render_template("supervisor/orders.html")


# ================================
# صفحه مدیریت قیمت‌ها
# ================================
@supervisor_bp.route("/pricing")
def pricing():
    redirect_resp = require_supervisor()
    if redirect_resp:
        return redirect_resp

    return render_template("supervisor/pricing.html")


# ================================
# API: داده‌های داشبورد
# ================================
@supervisor_bp.route("/api/dashboard-stats", methods=["GET"])
def api_dashboard_stats():
    if session.get("role") != "supervisor":
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    try:
        stats = get_dashboard_summary()
        return jsonify({"ok": True, "stats": stats})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ================================
# API: لیست BOMهای در انتظار بررسی
# ================================
@supervisor_bp.route("/api/pending-archives", methods=["GET"])
def api_pending_archives():
    if session.get("role") != "supervisor":
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    try:
        items = (
            CustomProductArchive.query
            .filter(
                (CustomProductArchive.status == None) |  # noqa: E711
                (CustomProductArchive.status == "") |
                (CustomProductArchive.status == "draft")
            )
            .order_by(CustomProductArchive.created_at.desc())
            .limit(200)
            .all()
        )

        out = []
        for it in items:
            out.append({
                "id": it.id,
                "product_name": it.product_name,
                "product_code": it.product_code,
                "group_slug": it.group_slug,
                "created_at": it.created_at.isoformat() if it.created_at else None,
                "created_by": it.created_by.username if getattr(it, "created_by", None) else None,
                "edit_url": url_for("user.custom_product", group_slug=it.group_slug, archive_id=it.id, supervisor=1, return_to="supervisor.dashboard"),
            })

        return jsonify({"ok": True, "items": out, "timestamp": now_utc_plus_0330().isoformat()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ================================
# API: گزارش‌های سایر کاربران
# ================================
@supervisor_bp.route("/api/user-reports", methods=["GET"])
def api_user_reports():
    if session.get("role") != "supervisor":
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    # TODO: در حال توسعه
    reports = []
    return jsonify({"ok": True, "reports": reports})


# ================================
# API: قیمت‌گذاری
# ================================
@supervisor_bp.route("/api/pricing-config", methods=["GET"])
def api_pricing_config():
    if session.get("role") != "supervisor":
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    # TODO: در حال توسعه
    config = {
        "laser_lift_fee": 0,
        "laser_meter_fee": 0,
        "overhead_percent": 0,
    }

    return jsonify({"ok": True, "config": config})


@supervisor_bp.route("/api/pricing-config", methods=["POST"])
def api_pricing_config_update():
    if session.get("role") != "supervisor":
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    try:
        data = request.get_json() or {}
        # TODO: در حال توسعه - ذخیره تنظیمات قیمت
        return jsonify({"ok": True, "message": "Settings updated"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400
