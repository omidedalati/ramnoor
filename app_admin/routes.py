# app_admin/routes.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
from typing import Any, Dict, List

import pandas as pd
from flask import (
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import login_required, current_user

from core.db import db
from core.models import User, VALID_ROLES
from core.security import roles_required
from core.admin_service import (
    DATA_PATH,
    FILES,
    list_datasets_meta,
    load_table,
)

from . import app_admin_bp


# ---------------------------
# ✅ Guard: همه روت‌های app_admin فقط برای رول مجاز
# ---------------------------
@app_admin_bp.before_request
@login_required
@roles_required("app_admin")   # اگر خواستی admin هم دسترسی داشته باشه: ("app_admin","admin")
def _guard_app_admin():
    pass


# ---------------------------
# Helpers (NO backup / NO log)
# ---------------------------
def _excel_path_for_key(key: str) -> str:
    filename = FILES[key]["filename"]
    return os.path.join(DATA_PATH, filename)


def _ensure_required_cols(df: pd.DataFrame, meta: Dict[str, Any]) -> pd.DataFrame:
    key_col = meta["key_col"]
    name_col = meta["name_col"]

    ensure_defaults: Dict[str, Any] = meta.get("ensure_cols_defaults", {}) or {}
    for col, default in ensure_defaults.items():
        if col not in df.columns:
            df[col] = default

    if key_col not in df.columns:
        df[key_col] = None
    if name_col not in df.columns:
        df[name_col] = ""

    for col in meta.get("price_cols", []) or []:
        if col not in df.columns:
            df[col] = 0.0

    for c in [
        meta.get("weight_col"),
        meta.get("global_price_col"),
        meta.get("category_col"),
        meta.get("weight_per_meter_col"),
    ]:
        if c and c not in df.columns:
            if ("قیمت" in c) or ("وزن" in c) or ("per" in str(c).lower()):
                df[c] = 0.0
            else:
                df[c] = ""

    if "آخرین_تغییر" not in df.columns:
        df["آخرین_تغییر"] = None
    if "آخرین_کاربر" not in df.columns:
        df["آخرین_کاربر"] = None

    return df


def _numeric_cols(meta: Dict[str, Any], dataset_key: str) -> List[str]:
    cols: List[str] = []
    cols += (meta.get("price_cols", []) or [])
    for c in [meta.get("weight_col"), meta.get("global_price_col"), meta.get("weight_per_meter_col")]:
        if c:
            cols.append(c)


    out: List[str] = []
    for c in cols:
        if c and c not in out:
            out.append(c)
    return out


def _write_table_no_log(key: str, df: pd.DataFrame) -> None:
    path = _excel_path_for_key(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_excel(path, index=False, engine="openpyxl")


# ---------------------------
# Pages
# ---------------------------
@app_admin_bp.route("/")
def dashboard():
    metas = list_datasets_meta()
    counts = {}
    for m in metas:
        k = m["key"]
        try:
            df, _ = load_table(k)
            counts[k] = 0 if df is None else int(len(df))
        except Exception:
            counts[k] = 0
    return render_template("app_admin/dashboard.html", metas=metas, counts=counts)


@app_admin_bp.route("/dataset/<key>")
def dataset_view(key: str):
    if key not in FILES:
        flash("dataset_key نامعتبر است", "danger")
        return redirect(url_for("app_admin.dashboard"))

    df, meta = load_table(key)
    if df is None:
        df = pd.DataFrame()

    df = _ensure_required_cols(df, meta)

    key_col = meta["key_col"]
    name_col = meta["name_col"]
    preferred = [key_col, name_col] + (meta.get("price_cols", []) or [])
    ordered: List[str] = []
    for c in preferred:
        if c in df.columns and c not in ordered:
            ordered.append(c)
    for c in df.columns:
        if c not in ordered:
            ordered.append(c)

    df = df[ordered]
    rows = df.fillna("").to_dict(orient="records")

    return render_template(
        "app_admin/dataset.html",
        dataset_key=key,
        meta=meta,
        columns=ordered,
        rows=rows,
        numeric_cols=_numeric_cols(meta, key),
    )


# ---------------------------
# Actions: insert / delete only
# ---------------------------
@app_admin_bp.route("/dataset/<key>/insert_row", methods=["POST"])
def insert_row(key: str):
    if key not in FILES:
        return jsonify({"ok": False, "error": "dataset_key نامعتبر است"}), 400

    payload = request.get_json(silent=True) or {}
    row_in = payload.get("row")
    if not isinstance(row_in, dict):
        return jsonify({"ok": False, "error": "فرمت row نامعتبر است"}), 400

    df, meta = load_table(key)
    if df is None:
        df = pd.DataFrame()
    df = _ensure_required_cols(df, meta)

    new_row: Dict[str, Any] = {}
    ensure_defaults: Dict[str, Any] = meta.get("ensure_cols_defaults", {}) or {}

    for c in df.columns:
        if c in row_in:
            new_row[c] = row_in.get(c)
        elif c in ensure_defaults:
            new_row[c] = ensure_defaults[c]
        else:
            if ("قیمت" in c) or ("وزن" in c) or ("per" in str(c).lower()):
                new_row[c] = 0.0
            else:
                new_row[c] = ""

    new_row["آخرین_کاربر"] = getattr(current_user, "username", "app_admin")
    new_row["آخرین_تغییر"] = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")

    for c in _numeric_cols(meta, key):
        if c in df.columns:
            val = pd.to_numeric(new_row.get(c), errors="coerce")
            new_row[c] = 0.0 if pd.isna(val) else float(val)

    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    _write_table_no_log(key, df)
    return jsonify({"ok": True})


@app_admin_bp.route("/dataset/<key>/delete_row", methods=["POST"])
def delete_row(key: str):
    if key not in FILES:
        return jsonify({"ok": False, "error": "dataset_key نامعتبر است"}), 400

    payload = request.get_json(silent=True) or {}
    row_index = payload.get("row_index")

    df, meta = load_table(key)
    if df is None or df.empty:
        return jsonify({"ok": False, "error": "جدول خالی است"}), 400

    try:
        idx = int(row_index)
    except Exception:
        return jsonify({"ok": False, "error": "row_index نامعتبر است"}), 400

    if idx < 0 or idx >= len(df):
        return jsonify({"ok": False, "error": "row_index خارج از محدوده است"}), 400

    df = _ensure_required_cols(df, meta)
    df = df.drop(df.index[idx]).reset_index(drop=True)
    _write_table_no_log(key, df)
    return jsonify({"ok": True})


# ---------------------------
# Users management
# ---------------------------
@app_admin_bp.route("/users")
def users_list():
    users = User.query.order_by(User.id.desc()).all()
    return render_template("app_admin/users.html", users=users, roles=VALID_ROLES)


@app_admin_bp.route("/users/create", methods=["GET", "POST"])
def users_create():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = (request.form.get("password") or "").strip()
        role = (request.form.get("role") or "user").strip()

        if not username or not password:
            flash("نام کاربری و رمز عبور اجباری است.", "danger")
            return redirect(url_for("app_admin.users_create"))

        if role not in VALID_ROLES:
            flash("نقش نامعتبر است.", "danger")
            return redirect(url_for("app_admin.users_create"))

        if User.query.filter_by(username=username).first():
            flash("این نام کاربری قبلاً ثبت شده.", "danger")
            return redirect(url_for("app_admin.users_create"))

        if len(password) < 6:
            flash("رمز عبور باید حداقل ۶ کاراکتر باشد.", "danger")
            return redirect(url_for("app_admin.users_create"))

        u = User(username=username, role=role, is_active=True)
        u.set_password(password)
        db.session.add(u)
        db.session.commit()

        flash("کاربر ایجاد شد ✅", "success")
        return redirect(url_for("app_admin.users_list"))

    return render_template("app_admin/user_create.html", roles=VALID_ROLES)


@app_admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
def users_toggle(user_id: int):
    u = db.session.get(User, user_id)
    if not u:
        flash("کاربر پیدا نشد.", "danger")
        return redirect(url_for("app_admin.users_list"))

    if u.id == current_user.id:
        flash("نمی‌تونی خودت رو غیرفعال کنی.", "danger")
        return redirect(url_for("app_admin.users_list"))

    u.is_active = not u.is_active
    db.session.commit()
    flash("وضعیت کاربر تغییر کرد.", "success")
    return redirect(url_for("app_admin.users_list"))


@app_admin_bp.route("/users/<int:user_id>/reset_password", methods=["POST"])
def users_reset_password(user_id: int):
    new_pass = (request.form.get("new_password") or "").strip()
    if len(new_pass) < 6:
        flash("رمز جدید باید حداقل ۶ کاراکتر باشد.", "danger")
        return redirect(url_for("app_admin.users_list"))

    u = db.session.get(User, user_id)
    if not u:
        flash("کاربر پیدا نشد.", "danger")
        return redirect(url_for("app_admin.users_list"))

    u.set_password(new_pass)
    db.session.commit()
    flash("رمز عبور ریست شد ✅", "success")
    return redirect(url_for("app_admin.users_list"))
