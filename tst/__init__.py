# tst/__init__.py
# -*- coding: utf-8 -*-

import os
from flask import Blueprint, request, jsonify

from core.admin_service import FILES, load_table
from core.custom_product_lines_service import (
    search_pipe_catalog,
    set_ring_sheet_for_product,
    build_rings_from_pipes,
    get_product_lines,
)

tst_bp = Blueprint("tst", __name__, url_prefix="/tst")


def _enabled() -> bool:
    # فقط وقتی خودت فعالش کنی
    return os.getenv("TST_ENABLED", "0").strip() in ("1", "true", "True", "YES", "yes")


def _local_only() -> bool:
    # فقط لوکال
    ip = (request.remote_addr or "").strip()
    return ip in ("127.0.0.1", "::1")


@tst_bp.before_request
def _guard():
    if not _enabled():
        return jsonify({"ok": False, "error": "disabled"}), 404
    if not _local_only():
        return jsonify({"ok": False, "error": "local_only"}), 403


@tst_bp.get("/api/pipe")
def api_pipe():
    if "pipe" not in FILES:
        return jsonify({"ok": False, "error": "missing_pipe_dataset"}), 500

    q = (request.args.get("q") or "").strip()
    try:
        limit = int(request.args.get("limit") or 400)
    except Exception:
        limit = 400

    df, meta = load_table("pipe")
    rows = [] if df is None else df.to_dict(orient="records")
    items = search_pipe_catalog(rows, meta, q, limit=limit)

    return jsonify({"ok": True, "count": len(items), "items": items})


@tst_bp.post("/api/ring/sheet/set")
def api_ring_sheet_set():
    data = request.get_json(silent=True) or {}
    product_id = (data.get("product_id") or "default").strip() or "default"
    sheet_item_key = (data.get("sheet_item_key") or "").strip()
    out = set_ring_sheet_for_product(product_id, sheet_item_key)
    return jsonify(out), (200 if out.get("ok") else 400)


@tst_bp.post("/api/ring/sync_from_pipes")
def api_ring_sync():
    data = request.get_json(silent=True) or {}
    product_id = (data.get("product_id") or "default").strip() or "default"
    pipes = data.get("pipes") or []
    out = build_rings_from_pipes(product_id, pipes)
    return jsonify(out), (200 if out.get("ok") else 400)


@tst_bp.get("/api/custom_product/lines")
def api_custom_lines():
    product_id = (request.args.get("product_id") or "default").strip() or "default"
    out = get_product_lines(product_id)
    return jsonify(out), (200 if out.get("ok") else 400)
