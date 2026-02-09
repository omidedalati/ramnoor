# core/plate_bracket.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from core.admin_service import load_table
from core.common import to_str, to_float, is_blank
from core.custom_product_state import _save_state
from core.item_detail import build_item_detail_payload


# -------------------------------
# Config
# -------------------------------
PLATE_BRACKET_DATASET_KEY = "plate_bracket"   # باید داخل FILES باشد
DEFAULT_PLATE_LIFTS = 5.0                    # هر پلیت 5 لیفت
DEFAULT_GUSSET_LIFTS = 1.0                   # لچکی 1 لیفت


# -------------------------------
# Digits helpers (fa/ar -> en)
# -------------------------------
_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _digits_fa_to_en(s: str) -> str:
    if not s:
        return ""
    try:
        return s.translate(_FA_DIGITS)
    except Exception:
        return s


# -------------------------------
# Small utils
# -------------------------------
def _norm_ws(x: Any) -> str:
    return " ".join(to_str(x).split())


def _safe_float(x: Any, default: Optional[float] = None) -> Optional[float]:
    v = to_float(x, None)
    if v is None:
        return default
    try:
        return float(v)
    except Exception:
        return default


def _extract_first_number(text: Any) -> Optional[float]:
    """
    استخراج اولین عدد (مثل 6 یا 6.5) از رشته (با پشتیبانی از اعداد فارسی/عربی).
    """
    s = _digits_fa_to_en(_norm_ws(text))
    if not s:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _detect_kind_from_name(item_name: str) -> str:
    n = _norm_ws(item_name)
    if "لچکی" in n:
        return "gusset"
    if "پلیت" in n or "پليت" in n or "plate" in n.lower():
        return "plate"
    return "plate"


def _get_max_pipe_outer_d_mm_from_state(state: Dict[str, Any]) -> float:
    """
    تلاش برای پیدا کردن بزرگ‌ترین قطر خارجی لوله از state.
    - اگر state["max_pipe_outer_d_mm"] ست شده بود: همان
    - وگرنه از state["pipes"] یا state["bom"] یا state["bom_lines"] (اگر موجود باشد) می‌گردد.
    """
    v = _safe_float(state.get("max_pipe_outer_d_mm"), None)
    if v is not None and v > 0:
        return float(v)

    candidates: List[Dict[str, Any]] = []
    for k in ("pipes", "bom", "bom_lines"):
        x = state.get(k)
        if isinstance(x, list):
            candidates = x
            break

    mx = 0.0
    for ln in candidates or []:
        if not isinstance(ln, dict):
            continue
        # اگر BOM باشد، فقط pipeها را حساب کن
        if ("line_kind" in ln) and (to_str(ln.get("line_kind")) != "pipe"):
            continue
        od = _safe_float(ln.get("outer_d_mm"), None)
        if od is None:
            continue
        if od > mx:
            mx = float(od)

    return float(mx)


def compute_pipe_circumference_mm_from_max_od(max_pipe_outer_d_mm: Optional[float]) -> float:
    od = _safe_float(max_pipe_outer_d_mm, 0.0) or 0.0
    if od <= 0:
        return 0.0
    return float(math.pi * od)


# -------------------------------
# Sheet price by thickness category
# -------------------------------
def _find_sheet_price_per_kg_by_thickness_category(
    category_name: str,
    *,
    sheet_dataset_key: str = "sheet",
) -> Tuple[Optional[float], Optional[str]]:
    """
    قیمت/کیلو ورق را از دیتاست sheet بر اساس ستون دسته ضخامت پیدا می‌کند.
    """
    df, meta = load_table(sheet_dataset_key)
    if df is None or df.empty:
        return None, "empty_sheet_dataset"

    rows = df.to_dict(orient="records")

    cat_col = to_str(meta.get("category_col") or "دسته ضخامت").strip() or "دسته ضخامت"

    cols = meta.get("price_cols") or []
    price_col = to_str(cols[0]).strip() if isinstance(cols, (list, tuple)) and cols else ""
    if not price_col:
        # fallbackهای رایج
        for alt in ("قیمت_کیلو", "price_per_kg", "unit_price", "قیمت"):
            if alt in df.columns:
                price_col = alt
                break
    if not price_col:
        price_col = "قیمت_کیلو"

    wanted = _norm_ws(category_name)
    if not wanted:
        return None, "missing_thickness_category"

    # match دقیق
    for r in rows:
        if _norm_ws(r.get(cat_col)) == wanted:
            p = _safe_float(r.get(price_col), None)
            if p is not None and p >= 0:
                return float(p), None

    # contains
    for r in rows:
        if wanted and (wanted in _norm_ws(r.get(cat_col))):
            p = _safe_float(r.get(price_col), None)
            if p is not None and p >= 0:
                return float(p), None

    return None, "sheet_price_not_found_for_category"


# -------------------------------
# Laser price per meter by thickness
# -------------------------------
def _find_laser_price_per_meter_by_thickness_mm(
    thickness_mm: float,
    laser_rows: List[Dict[str, Any]],
    laser_meta: Dict[str, Any],
) -> Tuple[Optional[float], Optional[str]]:
    """
    قیمت لیزر (ریال/متر) برای ضخامت را پیدا می‌کند.
    - اگر ستون ضخامت داشته باشد: match دقیق
    - وگرنه از متن پارامتر/شرح عدد می‌کشد و نزدیک‌ترین را انتخاب می‌کند.
    """
    if not laser_rows:
        return None, "empty_laser_dataset"

    t = _safe_float(thickness_mm, None)
    if t is None or t <= 0:
        return None, "invalid_thickness_mm"
    t = float(t)

    cols = laser_meta.get("price_cols") or []
    price_col = to_str(cols[0]).strip() if isinstance(cols, (list, tuple)) and cols else ""
    if not price_col:
        price_col = "قیمت"

    # تلاش 1: ستون ضخامت
    thickness_cols: List[str] = []
    sample_keys = list((laser_rows[0] or {}).keys())
    for c in ("ضخامت", "Thickness", "thickness", "t", "T"):
        for sk in sample_keys:
            if _norm_ws(sk) == c:
                thickness_cols.append(sk)

    for r in laser_rows:
        for tc in thickness_cols:
            tv = _safe_float(r.get(tc), None)
            if tv is None:
                continue
            if abs(float(tv) - t) < 1e-6:
                p = _safe_float(r.get(price_col), None)
                if p is not None and p >= 0:
                    return float(p), None

    # تلاش 2: استخراج عدد از متن
    key_col = to_str(laser_meta.get("key_col") or "پارامتر").strip() or "پارامتر"
    name_col = to_str(laser_meta.get("name_col") or "شرح").strip() or "شرح"

    best: Optional[Tuple[float, float]] = None  # (diff, price)

    for r in laser_rows:
        blob = f"{to_str(r.get(key_col))} {to_str(r.get(name_col))}"
        tv = _extract_first_number(blob)
        if tv is None:
            continue
        diff = abs(float(tv) - t)
        p = _safe_float(r.get(price_col), None)
        if p is None or p < 0:
            continue
        if best is None or diff < best[0]:
            best = (diff, float(p))

    if best is None:
        return None, "laser_price_not_found_for_thickness"

    return float(best[1]), None


# -------------------------------
# Extract fields using build_item_detail_payload (uses admin_service pb_* mapping)
# -------------------------------
def _extract_pb_fields_via_item_detail(
    row: Dict[str, Any],
    meta_pb: Dict[str, Any],
) -> Dict[str, Any]:
    """
    اینجا عمداً از build_item_detail_payload استفاده می‌کنیم تا:
    - pb_weight_col / pb_category_col / pb_perimeter_col / ... که در admin_service تعریف کردی
      دقیقاً اعمال شود.
    """
    detail = build_item_detail_payload(PLATE_BRACKET_DATASET_KEY, row, meta_pb)
    base = (detail or {}).get("base") or {}

    # item_name از name_col
    name_col = to_str(meta_pb.get("name_col") or "نام کالا").strip() or "نام کالا"
    item_name = to_str(row.get(name_col)) or to_str(base.get("item_name")) or ""

    thickness_mm = _safe_float(base.get("thickness_mm"), None)
    weight_kg_each = _safe_float(base.get("weight_kg"), 0.0) or 0.0
    dims_text = to_str(base.get("dims_text"))
    thickness_category = to_str(base.get("thickness_category"))
    perimeter_mm = _safe_float(base.get("perimeter_mm"), 0.0) or 0.0

    kind = _detect_kind_from_name(item_name)

    # fallback ضخامت اگر خالی بود
    if thickness_mm is None or thickness_mm <= 0:
        g = _extract_first_number(thickness_category) or _extract_first_number(item_name)
        if g and g > 0:
            thickness_mm = float(g)

    return {
        "item_name": item_name,
        "kind": kind,
        "thickness_mm": thickness_mm,
        "dims": dims_text,
        "weight_kg": float(weight_kg_each),
        "thickness_category": thickness_category,
        "perimeter_mm": float(perimeter_mm),
        "detail": detail,  # اختیاری برای debug/UI
    }


# -------------------------------
# Build computed lines
# -------------------------------
def build_plate_bracket_lines(
    product_id: str,
    state: Dict[str, Any],
    *,
    sheet_dataset_key: str = "sheet",
    laser_dataset_key: str = "laser_cut",
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    از state["plate_bracket_items"] می‌خواند و Line خروجی می‌سازد.

    item structure in state:
      {
        "line_id": "...",
        "item_key": "...",                # معمولاً همان key_col دیتاست plate_bracket
        "qty": 1,
        "kind": "plate"|"gusset" (اختیاری)
        "laser_path_m_override": 12.3 (اختیاری)
      }

    قواعد:
      - قیمت متریال: وزن * قیمت/کیلو ورق بر اساس "دسته ضخامت"
      - لچکی: مسیر لیزر = محیط(mm) -> متر ، lifts=1
      - پلیت: مسیر لیزر = (محیط + محیط بزرگ‌ترین لوله) -> متر ، lifts=5
      - مسیر لیزر قابل override باشد
    """
    pid = (product_id or "").strip() or "default"
    items = state.get("plate_bracket_items") or []
    if not isinstance(items, list) or not items:
        return [], None

    # --- load plate_bracket dataset
    df_pb, meta_pb = load_table(PLATE_BRACKET_DATASET_KEY)
    if df_pb is None or df_pb.empty:
        return [], "empty_plate_bracket_dataset"
    if not isinstance(meta_pb, dict):
        meta_pb = {}

    pb_rows = df_pb.to_dict(orient="records")
    key_col_pb = to_str(meta_pb.get("key_col") or "نام کالا").strip() or "نام کالا"

    # map for fast lookup
    pb_map: Dict[str, Dict[str, Any]] = {}
    for r in pb_rows:
        k = _norm_ws(r.get(key_col_pb))
        if k and k not in pb_map:
            pb_map[k] = r

    # --- load laser dataset once
    df_lz, meta_lz = load_table(laser_dataset_key)
    if df_lz is None or df_lz.empty:
        laser_rows: List[Dict[str, Any]] = []
    else:
        laser_rows = df_lz.to_dict(orient="records")
    if not isinstance(meta_lz, dict):
        meta_lz = {}

    # --- pipe circumference
    max_pipe_od = _get_max_pipe_outer_d_mm_from_state(state)
    pipe_circ_mm = compute_pipe_circumference_mm_from_max_od(max_pipe_od)

    # --- caches
    sheet_price_cache: Dict[str, Tuple[Optional[float], Optional[str]]] = {}
    laser_price_cache: Dict[float, Tuple[Optional[float], Optional[str]]] = {}

    out_lines: List[Dict[str, Any]] = []

    for it in items:
        if not isinstance(it, dict):
            continue

        line_id = _norm_ws(it.get("line_id"))
        item_key = _norm_ws(it.get("item_key"))
        if not line_id or not item_key:
            continue

        row = pb_map.get(item_key)
        if not row:
            # fallback: contains
            needle = item_key
            for k, rr in pb_map.items():
                if needle and (needle in k):
                    row = rr
                    break

        if not row:
            out_lines.append({
                "line_kind": "plate_bracket",
                "line_id": line_id,
                "dataset_key": PLATE_BRACKET_DATASET_KEY,
                "item_key": item_key,
                "item_name": item_key,
                "qty": _safe_float(it.get("qty"), 1.0) or 1.0,
                "errors": ["plate_bracket_item_not_found"],
            })
            continue

        # ✅ IMPORTANT: use admin_service pb_* mapping through item_detail payload
        f = _extract_pb_fields_via_item_detail(row, meta_pb)

        item_name = to_str(f.get("item_name")) or item_key
        kind = to_str(it.get("kind")) or to_str(f.get("kind"))
        kind = "gusset" if kind == "gusset" else "plate"

        qty = _safe_float(it.get("qty"), 1.0) or 1.0
        if qty <= 0:
            qty = 1.0

        thickness_mm = _safe_float(f.get("thickness_mm"), None)
        thickness_cat = to_str(f.get("thickness_category"))
        dims = to_str(f.get("dims"))

        weight_kg_each = _safe_float(f.get("weight_kg"), 0.0) or 0.0
        weight_kg_total = float(weight_kg_each * qty)

        # ---------------- material cost (sheet price by thickness category)
        sheet_ppk: Optional[float] = None
        sheet_err: Optional[str] = None
        material_cost: Optional[float] = None

        cat_key = _norm_ws(thickness_cat)
        if cat_key:
            if cat_key not in sheet_price_cache:
                sheet_price_cache[cat_key] = _find_sheet_price_per_kg_by_thickness_category(
                    cat_key, sheet_dataset_key=sheet_dataset_key
                )
            sheet_ppk, sheet_err = sheet_price_cache[cat_key]
        else:
            sheet_err = "missing_thickness_category"

        if sheet_ppk is not None:
            material_cost = float(weight_kg_total * float(sheet_ppk))

        # ---------------- laser path (mm -> m) + plate extra
        per_mm = _safe_float(f.get("perimeter_mm"), 0.0) or 0.0
        extra_mm = pipe_circ_mm if kind == "plate" else 0.0
        path_m_default = float((per_mm + extra_mm) / 1000.0)

        path_override = _safe_float(it.get("laser_path_m_override"), None)
        path_m = float(path_override) if (path_override is not None and path_override >= 0) else path_m_default

        lifts = DEFAULT_PLATE_LIFTS if kind == "plate" else DEFAULT_GUSSET_LIFTS

        # ---------------- laser unit price by thickness
        laser_price_pm: Optional[float] = None
        laser_err: Optional[str] = None
        laser_cost: Optional[float] = None

        if thickness_mm is not None and thickness_mm > 0:
            tkey = float(thickness_mm)
            if tkey not in laser_price_cache:
                laser_price_cache[tkey] = _find_laser_price_per_meter_by_thickness_mm(
                    tkey, laser_rows, meta_lz
                )
            laser_price_pm, laser_err = laser_price_cache[tkey]
        else:
            laser_err = "missing_thickness_mm_for_laser"

        if laser_price_pm is not None:
            laser_cost = float(laser_price_pm) * float(path_m) * float(lifts) * float(qty)

        out_lines.append({
            "line_kind": "plate_bracket",
            "line_id": line_id,
            "item_kind": kind,  # plate | gusset
            "dataset_key": PLATE_BRACKET_DATASET_KEY,

            "item_key": item_key,
            "item_name": item_name,
            "qty": float(qty),

            "thickness_mm": thickness_mm,
            "thickness_category": thickness_cat,
            "dims": dims,

            "weight_kg_each": float(weight_kg_each),
            "weight_kg": float(weight_kg_total),

            # material
            "sheet_price_per_kg": sheet_ppk,
            "material_cost": material_cost,

            # laser
            "laser_price_per_m": laser_price_pm,
            "laser_lifts": float(lifts),
            "laser_path_m_default": float(path_m_default),
            "laser_path_m": float(path_m),
            "laser_path_editable": True,
            "laser_path_components_mm": {
                "perimeter_mm": float(per_mm),
                "pipe_circumference_mm": float(extra_mm),
                "max_pipe_outer_d_mm": float(max_pipe_od),
            },
            "laser_cost": laser_cost,

            # debug / errors
            "errors": [e for e in [sheet_err, laser_err] if e],
            "detail_base": (f.get("detail") or {}).get("base") or {},  # برای اینکه ببینی pb_weight_col چی داده
        })

    return out_lines, None


# -------------------------------
# State upsert helper
# -------------------------------
def upsert_plate_bracket_item_into_state(product_id: str, state: Dict[str, Any], item: Dict[str, Any]) -> Dict[str, Any]:
    """
    یک آیتم پلیت/لچکی را داخل state upsert می‌کند و ذخیره می‌کند.
    """
    pid = (product_id or "").strip() or "default"
    if not isinstance(item, dict):
        return {"ok": False, "error": "invalid_item"}

    line_id = _norm_ws(item.get("line_id"))
    item_key = _norm_ws(item.get("item_key"))
    if not line_id or not item_key:
        return {"ok": False, "error": "missing_line_id_or_item_key"}

    items = state.get("plate_bracket_items") or []
    if not isinstance(items, list):
        items = []

    found = False
    for i, it in enumerate(items):
        if isinstance(it, dict) and _norm_ws(it.get("line_id")) == line_id:
            items[i] = {**it, **item}
            found = True
            break

    if not found:
        items.append(item)

    state["plate_bracket_items"] = items
    _save_state(pid, state)

    return {"ok": True, "product_id": pid, "line_id": line_id, "count": len(items)}
