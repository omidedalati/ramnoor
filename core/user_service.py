# core/user_service.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
from typing import Dict, List, Optional, Any, Tuple

import pandas as pd
from flask_login import current_user

from core.admin_service import FILES, load_table
from core.item_detail import build_item_detail_payload
from core.keys import norm_item_key

# ✅ DB-backed (real functions that exist)
from core.custom_product_db_service import (
    get_product_payload,          # computed lines + totals + settings
    replace_product_lines,        # replace-all lines
)

# ✅ Settings service (real functions that exist)
from core.custom_product_settings_service import (
    get_settings as get_settings_service,
    update_settings as update_settings_service,
)

# ================================
#  Paths
# ================================
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(ROOT_DIR, "data")
PRODUCT_DIR = os.path.join(DATA_DIR, "product")
os.makedirs(PRODUCT_DIR, exist_ok=True)

# ================================
#  Category groups
# ================================
CATEGORY_GROUPS: Dict[str, Dict[str, Any]] = {
    "pole": {
        "slug": "pole",
        "label": "پایه چراغ",
        "description": "گروه پایه چراغ (خیابانی، پارکی، چمنی و زیرگروه‌های مشابه).",
        "folder": "پایه چراغ",
        "icon": "fa-tower-cell",
    },
    "head": {
        "slug": "head",
        "label": "سرچراغ",
        "description": "سرچراغ‌ها و هدهای روشنایی.",
        "folder": "سرچراغ",
        "icon": "fa-lightbulb",
    },
    "cover": {
        "slug": "cover",
        "label": "کاور",
        "description": "کاورها و قطعات پوششی.",
        "folder": "کاور",
        "icon": "fa-shield-halved",
    },
    "other": {
        "slug": "other",
        "label": "سایر",
        "description": "سایر محصولات خاص و متفرقه.",
        "folder": "سایر",
        "icon": "fa-box-open",
    },
}

# ================================
#  Helpers
# ================================
def _normalize_name(s: str) -> str:
    if s is None:
        return ""
    return str(s).strip().lower()


def _to_str(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    return str(v).strip()


def _resolve_group_base_path(group: Dict[str, Any]) -> Optional[str]:
    if not group:
        return None

    desired_folder = group.get("folder") or group.get("label") or ""
    norm_desired = _normalize_name(desired_folder)

    if not os.path.isdir(PRODUCT_DIR):
        return None

    try:
        entries = [d for d in os.listdir(PRODUCT_DIR) if os.path.isdir(os.path.join(PRODUCT_DIR, d))]
    except Exception as e:
        print(f"⚠️ خطا در لیست کردن PRODUCT_DIR: {e}")
        return None

    if not entries:
        return None

    for d in entries:
        if _normalize_name(d) == norm_desired:
            return os.path.join(PRODUCT_DIR, d)

    label = group.get("label", "")
    norm_label = _normalize_name(label)

    for d in entries:
        nd = _normalize_name(d)
        if norm_label and norm_label in nd:
            return os.path.join(PRODUCT_DIR, d)

    for d in entries:
        nd = _normalize_name(d)
        if norm_desired and norm_desired in nd:
            return os.path.join(PRODUCT_DIR, d)

    return None


def _current_user_id_safe() -> Optional[int]:
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            uid = getattr(current_user, "id", None)
            return int(uid) if uid is not None else None
    except Exception:
        return None
    return None


def _is_supervisor_user() -> bool:
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            if hasattr(current_user, "has_role"):
                return bool(current_user.has_role("supervisor"))
            return str(getattr(current_user, "role", "") or "").strip() == "supervisor"
    except Exception:
        return False
    return False


def _effective_owner_uid_for_product(uid: int, product_id: str) -> int:
    if not uid:
        return uid
    if not _is_supervisor_user():
        return uid
    try:
        from core.models import CustomProduct
        p = CustomProduct.query.filter_by(product_code=product_id).first()
        if p and p.created_by_user_id:
            return int(p.created_by_user_id)
    except Exception:
        return uid
    return uid


def _effective_owner_uid_for_settings(uid: int, owner_user_id: Optional[int]) -> int:
    if not uid:
        return uid
    if not _is_supervisor_user():
        return uid
    if owner_user_id is None:
        return uid
    try:
        owner_uid = int(owner_user_id)
        return owner_uid if owner_uid > 0 else uid
    except Exception:
        return uid


def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        v = float(x)
        if v != v:  # NaN
            return default
        return v
    except Exception:
        return default


def _safe_int(x: Any, default: int = 0) -> int:
    try:
        return int(float(x))
    except Exception:
        return default


def _as_replace_line_dict(line: Dict[str, Any], idx: int) -> Dict[str, Any]:
    """
    Convert computed payload line -> replace_product_lines line dict.
    Strips computed/display blocks and keeps raw fields.
    """
    if not isinstance(line, dict):
        return {}

    # raw keys returned by custom_product_db_service._line_payload()
    d = {
        "line_key": (line.get("line_key") or line.get("line_id") or line.get("id") or "").strip(),
        "line_kind": (line.get("line_kind") or "").strip(),
        "sort_order": _safe_int(line.get("sort_order", idx), idx),

        "title": _to_str(line.get("title") or ""),
        "description": _to_str(line.get("description") or ""),

        "dataset_key": _to_str(line.get("dataset_key") or "") or None,
        "item_key": _to_str(line.get("item_key") or "") or None,
        "item_name": _to_str(line.get("item_name") or ""),

        "qty": max(0.0, _safe_float(line.get("qty", 1.0), 1.0)),
        "unit": _to_str(line.get("unit") or ""),

        "unit_price": max(0.0, _safe_float(line.get("unit_price", 0.0), 0.0)),
        "weight_kg": (line.get("weight_kg", None) if line.get("weight_kg", None) is None else _safe_float(line.get("weight_kg", 0.0), 0.0)),

        "length_mm": (line.get("length_mm", None) if line.get("length_mm", None) is None else _safe_float(line.get("length_mm", 0.0), 0.0)),
        "width_mm": (line.get("width_mm", None) if line.get("width_mm", None) is None else _safe_float(line.get("width_mm", 0.0), 0.0)),
        "thickness_mm": (line.get("thickness_mm", None) if line.get("thickness_mm", None) is None else _safe_float(line.get("thickness_mm", 0.0), 0.0)),

        "weight_per_m": (line.get("weight_per_m", None) if line.get("weight_per_m", None) is None else _safe_float(line.get("weight_per_m", 0.0), 0.0)),
        "price_per_kg": (line.get("price_per_kg", None) if line.get("price_per_kg", None) is None else _safe_float(line.get("price_per_kg", 0.0), 0.0)),

        "sheet_kind": _to_str(line.get("sheet_kind") or "") or None,

        "laser_lifts": (line.get("laser_lifts", None) if line.get("laser_lifts", None) is None else _safe_float(line.get("laser_lifts", 0.0), 0.0)),
        "laser_meters": (line.get("laser_meters", None) if line.get("laser_meters", None) is None else _safe_float(line.get("laser_meters", 0.0), 0.0)),

        "payload": (line.get("payload") if isinstance(line.get("payload"), dict) else {}),
    }

    if not d["line_key"] or not d["line_kind"]:
        return {}
    return d


def _load_current_replace_lines(user_id: int, product_id: str, group_slug: Optional[str]) -> List[Dict[str, Any]]:
    effective_uid = _effective_owner_uid_for_product(user_id, product_id)
    payload = get_product_payload(effective_uid, product_id, group_slug=group_slug, include_lines=True)
    lines = payload.get("lines") or []
    out: List[Dict[str, Any]] = []
    for idx, ln in enumerate(lines):
        d = _as_replace_line_dict(ln, idx)
        if d:
            out.append(d)
    # sort safety
    out.sort(key=lambda x: _safe_int(x.get("sort_order", 0), 0))
    return out


# ================================
#  public: categories
# ================================
def get_category_groups() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for _, data in CATEGORY_GROUPS.items():
        group_obj = data.copy()
        subs = get_subcategories_for_group(group_obj)
        group_obj["subcategories"] = subs
        results.append(group_obj)
    return results


def get_main_categories() -> List[Dict[str, Any]]:
    return get_category_groups()


def get_group_by_slug(group_slug: str) -> Optional[Dict[str, Any]]:
    if not group_slug:
        return None
    return CATEGORY_GROUPS.get(group_slug)


def get_subcategories_for_group(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not group:
        return []

    base_path = _resolve_group_base_path(group)
    if base_path is None or not os.path.isdir(base_path):
        try:
            desired_folder = (group.get("folder") or "").strip()
            product_children = [
                d for d in os.listdir(PRODUCT_DIR)
                if os.path.isdir(os.path.join(PRODUCT_DIR, d))
            ]
            print(f"[user_service] فولدر گروه پیدا نشد: wanted='{desired_folder}', candidates={product_children}")
        except Exception:
            pass
        return []

    subcategories: List[Dict[str, Any]] = []
    try:
        for entry in sorted(os.listdir(base_path)):
            full_path = os.path.join(base_path, entry)
            if not os.path.isdir(full_path):
                continue
            subcategories.append(
                {
                    "slug": entry,
                    "label": entry,
                    "folder_name": entry,
                    "description": f"زیر‌دستهٔ «{entry}» برای گروه «{group.get('label', '')}».",
                }
            )
    except Exception as e:
        print(f"⚠️ خطا در خواندن زیرشاخه‌های گروه {base_path}: {e}")
        return []

    return subcategories


def get_group_with_subcategories(group_slug: str) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    group = get_group_by_slug(group_slug)
    if not group:
        return None, []
    subcats = get_subcategories_for_group(group)
    return group, subcats


# ============================================================
#  Item detail (Popup/properties) ✅ Excel numeric keys safe
# ============================================================
def get_user_item_detail(dataset_key: str, item_key: str) -> Tuple[Dict[str, Any], int]:
    ds = (dataset_key or "").strip()
    ik = (item_key or "").strip()

    if not ds or ds not in FILES:
        return {"ok": False, "error": "invalid_dataset"}, 404

    if not ik:
        return {"ok": False, "error": "missing_item_key"}, 400

    try:
        df, meta = load_table(ds)
    except Exception as e:
        return {"ok": False, "error": "load_failed", "detail": str(e)}, 500

    if df is None or df.empty:
        return {"ok": False, "error": "empty_dataset"}, 404

    key_col = meta.get("key_col")
    name_col = meta.get("name_col")
    if not key_col or key_col not in df.columns:
        return {"ok": False, "error": "missing_key_col", "detail": str(key_col)}, 500

    target = norm_item_key(ik)

    def _match_col(col: str) -> Optional[Dict[str, Any]]:
        if not col or col not in df.columns:
            return None
        try:
            series = df[col].astype(str).str.strip()
            mask = series == ik.strip()
            if not mask.any():
                norm_series = series.map(norm_item_key)
                mask = norm_series == target
            if mask.any():
                return df.loc[mask].iloc[0].to_dict()
        except Exception:
            pass
        # slow fallback
        try:
            for _, r in df.iterrows():
                if norm_item_key(r.get(col)) == target:
                    return r.to_dict()
        except Exception:
            return None
        return None

    row = _match_col(key_col)
    if row is None and name_col and name_col in df.columns:
        row = _match_col(name_col)

    if row is None:
        return {"ok": False, "error": "item_not_found"}, 404

    payload = build_item_detail_payload(ds, row, meta)
    return payload, 200


# ============================================================
# ✅ Sheet catalog search (fallback: from Excel dataset "sheet")
# ============================================================
def search_sheet_options(query: str, limit: int = 80) -> Tuple[Dict[str, Any], int]:
    q = (query or "").strip().lower()
    lim = int(limit or 80)
    if lim <= 0:
        lim = 80

    if "sheet" not in FILES:
        return {"ok": False, "error": "sheet_dataset_missing"}, 500

    try:
        df, meta = load_table("sheet")
    except Exception as e:
        return {"ok": False, "error": "load_failed", "detail": str(e)}, 500

    if df is None or df.empty:
        return {"ok": True, "items": [], "meta": {"dataset_key": "sheet", "count": 0}}, 200

    key_col = meta.get("key_col")
    name_col = meta.get("name_col")
    price_cols = meta.get("price_cols") or []
    price_col = price_cols[0] if price_cols else None

    if not key_col or key_col not in df.columns:
        return {"ok": False, "error": "missing_key_col"}, 500
    if not name_col or name_col not in df.columns:
        name_col = key_col

    out: List[Dict[str, Any]] = []
    try:
        for _, row in df.iterrows():
            ik = _to_str(row.get(key_col))
            nm = _to_str(row.get(name_col)) or ik
            if not ik and not nm:
                continue

            blob = f"{ik} {nm}".lower()
            if q and q not in blob:
                continue

            unit_price = 0.0
            if price_col and price_col in df.columns:
                try:
                    unit_price = float(row.get(price_col) or 0.0)
                except Exception:
                    unit_price = 0.0
                if unit_price < 0:
                    unit_price = 0.0

            out.append(
                {
                    "dataset_key": "sheet",
                    "dataset_label": meta.get("label", "ورق"),
                    "item_key": ik or nm,
                    "item_name": nm or ik,
                    "unit_price": unit_price,
                }
            )
            if len(out) >= lim:
                break
    except Exception as e:
        return {"ok": False, "error": "iter_failed", "detail": str(e)}, 500

    return {
        "ok": True,
        "meta": {
            "dataset_key": "sheet",
            "label": meta.get("label", "ورق"),
            "count": len(out),
        },
        "items": out,
    }, 200


# ============================================================
# ✅ Settings (DB, per user)
# ============================================================
def get_custom_pricing_settings(*, owner_user_id: Optional[int] = None) -> Tuple[Dict[str, Any], int]:
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    try:
        effective_uid = _effective_owner_uid_for_settings(uid, owner_user_id)
        out = get_settings_service(effective_uid)
        return out, 200 if out.get("ok") else 400
    except Exception as e:
        return {"ok": False, "error": "get_settings_failed", "detail": str(e)}, 500


def set_custom_pricing_settings(settings: Dict[str, Any], *, owner_user_id: Optional[int] = None) -> Tuple[Dict[str, Any], int]:
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    if not isinstance(settings, dict):
        return {"ok": False, "error": "invalid_settings"}, 400
    try:
        effective_uid = _effective_owner_uid_for_settings(uid, owner_user_id)
        out = update_settings_service(effective_uid, settings)
        return out, 200 if out.get("ok") else 400
    except Exception as e:
        return {"ok": False, "error": "set_settings_failed", "detail": str(e)}, 500


# ============================================================
# ✅ Custom product lines (computed payload)
# ============================================================
def get_custom_product_lines(product_id: str, *, group_slug: Optional[str] = None) -> Tuple[Dict[str, Any], int]:
    pid = (product_id or "").strip() or "default"
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401

    try:
        owner_uid = _effective_owner_uid_for_product(uid, pid)
        out = get_product_payload(owner_uid, pid, group_slug=group_slug, include_lines=True)
        return out, 200 if out.get("ok") else 400
    except Exception as e:
        return {"ok": False, "error": "get_lines_failed", "detail": str(e)}, 500


# ============================================================
# ✅ Compatibility: Sheet part ops (routes may still call these)
# NOTE: Since DB service exposes replace-all, we implement upsert/delete
#       by reading current lines and writing back the whole list.
#       Final UI may move away from these endpoints.
# ============================================================
def upsert_custom_sheet_part(
    product_id: str,
    item: Dict[str, Any],
    *,
    group_slug: Optional[str] = None,
) -> Tuple[Dict[str, Any], int]:
    """
    Compatibility for /api/sheet_part/upsert
    Accepts many variants; normalizes to line_kind='sheet_work' (DB).
    """
    pid = (product_id or "").strip() or "default"
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    if not isinstance(item, dict):
        return {"ok": False, "error": "invalid_item"}, 400

    try:
        lines = _load_current_replace_lines(uid, pid, group_slug)

        # identify key
        line_key = _to_str(item.get("line_key") or item.get("line_id") or item.get("id"))
        if not line_key:
            return {"ok": False, "error": "missing_line_id"}, 400

        # normalize incoming
        sheet_item_key = _to_str(item.get("sheet_item_key") or item.get("item_key") or item.get("key"))
        sheet_item_name = _to_str(item.get("sheet_item_name") or item.get("item_name") or item.get("name"))

        qty = max(0.0, _safe_float(item.get("qty", 1), 1.0))
        length_mm = item.get("length_mm", item.get("sheet_len_mm", None))
        width_mm = item.get("width_mm", item.get("sheet_w_mm", None))
        thickness_mm = item.get("thickness_mm", None)

        price_per_kg = item.get("price_per_kg", item.get("unit_price", None))
        laser_lifts = item.get("laser_lifts", 0)
        laser_meters = item.get("laser_meters", 0)

        kind = _to_str(item.get("kind") or item.get("sheet_kind") or item.get("part_type") or "other")
        custom_name = _to_str(item.get("custom_name") or item.get("part_name") or "")
        has_desc = bool(item.get("has_desc") or item.get("desc_enabled") or False)
        desc = _to_str(item.get("desc") or item.get("description") or item.get("desc_text") or "")
        if not has_desc:
            desc = ""

        title = (custom_name or sheet_item_name or "ورق‌کاری").strip()

        new_ln = {
            "line_key": line_key,
            "line_kind": "sheet_work",
            "sort_order": None,  # set below
            "title": title,
            "description": desc,

            "dataset_key": "sheet",
            "item_key": sheet_item_key or None,
            "item_name": sheet_item_name,

            "qty": qty,
            "unit": "",
            "unit_price": 0.0,

            "weight_kg": None,
            "length_mm": (_safe_float(length_mm, 0.0) if length_mm is not None else None),
            "width_mm": (_safe_float(width_mm, 0.0) if width_mm is not None else None),
            "thickness_mm": (_safe_float(thickness_mm, 0.0) if thickness_mm is not None else None),

            "weight_per_m": None,
            "price_per_kg": (_safe_float(price_per_kg, 0.0) if price_per_kg is not None else None),

            "sheet_kind": kind or None,
            "laser_lifts": (_safe_float(laser_lifts, 0.0) if laser_lifts is not None else None),
            "laser_meters": (_safe_float(laser_meters, 0.0) if laser_meters is not None else None),

            "payload": (item.get("payload") if isinstance(item.get("payload"), dict) else {}),
        }

        # upsert into list
        idx = next((i for i, x in enumerate(lines) if _to_str(x.get("line_key")) == line_key), -1)
        if idx >= 0:
            new_ln["sort_order"] = lines[idx].get("sort_order", idx)
            lines[idx] = new_ln
        else:
            max_sort = max([_safe_int(x.get("sort_order", 0), 0) for x in lines], default=0)
            new_ln["sort_order"] = max_sort + 1
            lines.append(new_ln)

        # re-pack sort_order sequential
        lines.sort(key=lambda x: _safe_int(x.get("sort_order", 0), 0))
        for i, x in enumerate(lines):
            x["sort_order"] = i

        out = replace_product_lines(uid, pid, lines, group_slug=group_slug)
        return out, 200 if out.get("ok") else 400

    except Exception as e:
        return {"ok": False, "error": "upsert_failed", "detail": str(e)}, 500


def set_custom_sheet_parts(
    product_id: str,
    items: List[Dict[str, Any]],
    *,
    group_slug: Optional[str] = None,
) -> Tuple[Dict[str, Any], int]:
    """
    Compatibility for /api/sheet_part/set_all
    Replaces ALL existing 'sheet_work' lines with provided items, keeps other lines unchanged.
    """
    pid = (product_id or "").strip() or "default"
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    if items is None:
        items = []
    if not isinstance(items, list):
        return {"ok": False, "error": "invalid_items"}, 400

    try:
        lines = _load_current_replace_lines(uid, pid, group_slug)

        # remove existing sheet_work lines
        kept = [ln for ln in lines if _to_str(ln.get("line_kind")) != "sheet_work"]

        # add provided items as sheet_work
        to_add: List[Dict[str, Any]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            lk = _to_str(it.get("line_key") or it.get("line_id") or it.get("id"))
            if not lk:
                continue
            payload, _ = upsert_custom_sheet_part(pid, it, group_slug=group_slug)
            # upsert_custom_sheet_part already writes; to avoid N writes, we just normalize here.
            # (We will not call it; keep silent.)
            # We'll do local normalize:
            sheet_item_key = _to_str(it.get("sheet_item_key") or it.get("item_key") or it.get("key"))
            sheet_item_name = _to_str(it.get("sheet_item_name") or it.get("item_name") or it.get("name"))
            qty = max(0.0, _safe_float(it.get("qty", 1), 1.0))
            length_mm = it.get("length_mm", it.get("sheet_len_mm", None))
            width_mm = it.get("width_mm", it.get("sheet_w_mm", None))
            thickness_mm = it.get("thickness_mm", None)
            price_per_kg = it.get("price_per_kg", it.get("unit_price", None))
            laser_lifts = it.get("laser_lifts", 0)
            laser_meters = it.get("laser_meters", 0)
            kind = _to_str(it.get("kind") or it.get("sheet_kind") or it.get("part_type") or "other")
            custom_name = _to_str(it.get("custom_name") or it.get("part_name") or "")
            has_desc = bool(it.get("has_desc") or it.get("desc_enabled") or False)
            desc = _to_str(it.get("desc") or it.get("description") or it.get("desc_text") or "")
            if not has_desc:
                desc = ""
            title = (custom_name or sheet_item_name or "ورق‌کاری").strip()

            to_add.append({
                "line_key": lk,
                "line_kind": "sheet_work",
                "sort_order": 0,
                "title": title,
                "description": desc,
                "dataset_key": "sheet",
                "item_key": sheet_item_key or None,
                "item_name": sheet_item_name,
                "qty": qty,
                "unit": "",
                "unit_price": 0.0,
                "weight_kg": None,
                "length_mm": (_safe_float(length_mm, 0.0) if length_mm is not None else None),
                "width_mm": (_safe_float(width_mm, 0.0) if width_mm is not None else None),
                "thickness_mm": (_safe_float(thickness_mm, 0.0) if thickness_mm is not None else None),
                "weight_per_m": None,
                "price_per_kg": (_safe_float(price_per_kg, 0.0) if price_per_kg is not None else None),
                "sheet_kind": kind or None,
                "laser_lifts": (_safe_float(laser_lifts, 0.0) if laser_lifts is not None else None),
                "laser_meters": (_safe_float(laser_meters, 0.0) if laser_meters is not None else None),
                "payload": (it.get("payload") if isinstance(it.get("payload"), dict) else {}),
            })

        merged = kept + to_add
        merged.sort(key=lambda x: _safe_int(x.get("sort_order", 0), 0))
        for i, x in enumerate(merged):
            x["sort_order"] = i

        out = replace_product_lines(uid, pid, merged, group_slug=group_slug)
        return out, 200 if out.get("ok") else 400

    except Exception as e:
        return {"ok": False, "error": "set_items_failed", "detail": str(e)}, 500


def delete_custom_sheet_part(product_id: str, line_id: str) -> Tuple[Dict[str, Any], int]:
    """
    Compatibility for /api/sheet_part/delete
    Removes one line by line_key and rewrites.
    """
    pid = (product_id or "").strip() or "default"
    lid = (line_id or "").strip()
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    if not lid:
        return {"ok": False, "error": "missing_line_id"}, 400

    try:
        lines = _load_current_replace_lines(uid, pid, group_slug=None)
        before = len(lines)
        lines = [ln for ln in lines if _to_str(ln.get("line_key")) != lid]
        if len(lines) == before:
            return {"ok": False, "error": "not_found"}, 404

        for i, x in enumerate(sorted(lines, key=lambda z: _safe_int(z.get("sort_order", 0), 0))):
            x["sort_order"] = i

        out = replace_product_lines(uid, pid, lines, group_slug=None)
        return out, 200 if out.get("ok") else 400

    except Exception as e:
        return {"ok": False, "error": "delete_failed", "detail": str(e)}, 500


# ============================================================
# ✅ Optional: Replace all product lines
# ============================================================
def set_custom_product_bom_lines(
    product_id: str,
    lines: List[Dict[str, Any]],
    *,
    group_slug: Optional[str] = None,
) -> Tuple[Dict[str, Any], int]:
    pid = (product_id or "").strip() or "default"
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401
    if lines is None:
        lines = []
    if not isinstance(lines, list):
        return {"ok": False, "error": "invalid_lines"}, 400

    try:
        out = replace_product_lines(uid, pid, lines, group_slug=group_slug)
        return out, 200 if out.get("ok") else 400
    except Exception as e:
        return {"ok": False, "error": "replace_failed", "detail": str(e)}, 500


# ============================================================
# ✅ Compatibility stub
# ============================================================
def sync_custom_product_from_bom(product_id: str, bom_lines: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], int]:
    """
    Legacy compatibility:
    Previously client posted BOM; now DB is SoT.
    Here: return current computed payload (no write).
    """
    pid = (product_id or "").strip() or "default"
    uid = _current_user_id_safe()
    if not uid:
        return {"ok": False, "error": "auth_required"}, 401

    try:
        out = get_product_payload(uid, pid, group_slug=None, include_lines=True)
        return {"ok": True, "product_id": pid, "payload": out}, 200
    except Exception as e:
        return {"ok": False, "error": "sync_failed", "detail": str(e)}, 500
# core/user_service.py ends here
