# core/dataset_resolver.py
# -*- coding: utf-8 -*-
# Resolve/Load دیتاست‌های خاص (sheet/laser/plate_bracket) + استخراج ویژگی‌ها
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import re

from core.admin_service import FILES, load_table
from core.common import to_str, to_float
from core.keys import norm_item_key


# =========================================================
# Helpers
# =========================================================

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

def _norm_ws(s: Any) -> str:
    return " ".join(to_str(s).split())

def _digits_fa_to_en(s: str) -> str:
    if not s:
        return ""
    try:
        return s.translate(_FA_DIGITS)
    except Exception:
        return s


# =========================================================
# Resolve dataset keys
# =========================================================

def _resolve_sheet_dataset_key() -> Optional[str]:
    for k in ("sheet", "sheets", "ورق", "sheet_price", "steel_sheet"):
        if k in FILES:
            return k
    return None


def _resolve_laser_dataset_key() -> Optional[str]:
    for k in ("laser", "لیزر", "laser_cut", "cut_laser", "برش لیزر"):
        if k in FILES:
            return k
    return None


def _resolve_plate_bracket_dataset_key() -> Optional[str]:
    # طبق admin_service.py کلید اصلی: plate_bracket
    for k in ("plate_bracket", "plate_brackets", "پلیت و لچکی", "plate_bracket_price"):
        if k in FILES:
            return k
    return None


# =========================================================
# Load sheet item by item_key (numeric-equivalent safe)
# =========================================================

def _load_sheet_item(sheet_item_key: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    ds = _resolve_sheet_dataset_key()
    if not ds:
        return None, None, "missing_sheet_dataset"

    df, meta = load_table(ds)
    if df is None or df.empty:
        return None, None, "empty_sheet_dataset"

    key_col = meta.get("key_col")
    if not key_col or key_col not in df.columns:
        return None, None, "missing_sheet_key_col"

    ik = to_str(sheet_item_key)
    if not ik:
        return None, None, "missing_sheet_item_key"

    target = norm_item_key(ik)
    series = df[key_col].astype(str).str.strip()

    # match مستقیم
    mask = series == ik.strip()
    if not mask.any():
        # match نرمال‌شده
        norm_series = series.map(norm_item_key)
        mask = norm_series == target

    if not mask.any():
        return None, None, "sheet_item_not_found"

    row = df.loc[mask].iloc[0].to_dict()
    return row, meta, None


# =========================================================
# Load plate_bracket item by item_key (string safe)
# (در فایل شما key_col = name_col = "نام کالا")
# =========================================================

def _load_plate_bracket_item(item_key: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    ds = _resolve_plate_bracket_dataset_key()
    if not ds:
        return None, None, "missing_plate_bracket_dataset"

    df, meta = load_table(ds)
    if df is None or df.empty:
        return None, None, "empty_plate_bracket_dataset"

    key_col = meta.get("key_col") or "نام کالا"
    if key_col not in df.columns:
        return None, None, "missing_plate_bracket_key_col"

    needle = _norm_ws(item_key)
    if not needle:
        return None, None, "missing_plate_bracket_item_key"

    series = df[key_col].astype(str).map(_norm_ws)

    # match دقیق
    mask = series == needle
    if not mask.any():
        # fallback: contains
        try:
            mask = series.str.contains(re.escape(needle), na=False)
        except Exception:
            mask = None

    if mask is None or (hasattr(mask, "any") and (not mask.any())):
        return None, None, "plate_bracket_item_not_found"

    row = df.loc[mask].iloc[0].to_dict()
    return row, meta, None


# =========================================================
# Load laser rows
# =========================================================

def _load_laser_rows() -> Tuple[List[Dict[str, Any]], Optional[str]]:
    ds = _resolve_laser_dataset_key()
    if not ds:
        return [], "missing_laser_dataset"

    df, _meta = load_table(ds)
    if df is None or df.empty:
        return [], "empty_laser_dataset"

    return df.to_dict(orient="records"), None


# =========================================================
# Sheet attribute extractors
# =========================================================

def _extract_sheet_thickness_mm(sheet_row: Dict[str, Any], sheet_meta: Dict[str, Any]) -> Optional[float]:
    th = to_float(sheet_row.get("ضخامت"), None)
    if th is not None and th > 0:
        return th

    for alt in ("thickness", "Thickness", "t", "T"):
        th2 = to_float(sheet_row.get(alt), None)
        if th2 is not None and th2 > 0:
            return th2

    return None


def _extract_sheet_price_per_kg(sheet_row: Dict[str, Any], sheet_meta: Dict[str, Any]) -> Optional[float]:
    price_cols = (sheet_meta.get("price_cols") or [])
    pcol = price_cols[0] if price_cols else None

    p = to_float(sheet_row.get(pcol), None) if pcol else None
    if p is not None:
        return p

    for alt in ("قیمت_کیلو", "price_per_kg", "unit_price", "قیمت"):
        p2 = to_float(sheet_row.get(alt), None)
        if p2 is not None:
            return p2

    return None


# =========================================================
# ✅ NEW: sheet price by thickness category (دسته ضخامت)
# =========================================================

def _find_sheet_price_per_kg_by_category(category: str) -> Tuple[Optional[float], Optional[str]]:
    """
    برای پلیت/لچکی: قیمت ورق از دیتاست ورق، بر اساس ستون دسته ضخامت.
    """
    ds = _resolve_sheet_dataset_key()
    if not ds:
        return None, "missing_sheet_dataset"

    df, meta = load_table(ds)
    if df is None or df.empty:
        return None, "empty_sheet_dataset"

    cat_col = meta.get("category_col") or "دسته ضخامت"
    if cat_col not in df.columns:
        return None, "missing_sheet_category_col"

    price_cols = (meta.get("price_cols") or [])
    pcol = price_cols[0] if price_cols else "قیمت_کیلو"
    if pcol not in df.columns:
        # اگر ستون قیمت طبق متا نبود، fallbackهای رایج
        for alt in ("قیمت_کیلو", "price_per_kg", "unit_price", "قیمت"):
            if alt in df.columns:
                pcol = alt
                break

    wanted = _norm_ws(category)
    if not wanted:
        return None, "missing_category"

    s_cat = df[cat_col].astype(str).map(_norm_ws)

    # match دقیق
    mask = s_cat == wanted
    if not mask.any():
        # fallback: contains
        try:
            mask = s_cat.str.contains(re.escape(wanted), na=False)
        except Exception:
            mask = None

    if mask is None or (hasattr(mask, "any") and (not mask.any())):
        return None, "sheet_category_not_found"

    # اولویت: اولین قیمت مثبت
    sub = df.loc[mask]
    for _, r in sub.iterrows():
        p = to_float(r.get(pcol), None)
        if p is not None and p > 0:
            return float(p), None

    # اگر همه صفر/خالی بودند
    p0 = to_float(sub.iloc[0].get(pcol), None)
    return (float(p0) if p0 is not None else None), None


# =========================================================
# ✅ NEW: laser unit price by thickness (mm)
# =========================================================

def _find_laser_unit_price_by_thickness_mm(thickness_mm: float) -> Tuple[Optional[float], Optional[str]]:
    """
    برای پلیت/لچکی: قیمت لیزر را بر اساس ضخامت پیدا می‌کند.
    فرض: ستون قیمت در دیتاست لیزر همان meta.price_cols[0] یا "قیمت" است
    و واحد آن «ریال بر متر مسیر» است.
    """
    rows, err = _load_laser_rows()
    if err:
        return None, err
    if not rows:
        return None, "empty_laser_dataset"

    t = to_float(thickness_mm, None)
    if t is None or t <= 0:
        return None, "invalid_thickness_mm"

    t_int = int(round(float(t)))

    def row_text(r: Dict[str, Any]) -> str:
        # کلیدهای رایج لیزر در فایل شما: پارامتر/شرح
        txt = " ".join([
            to_str(r.get("پارامتر")),
            to_str(r.get("شرح")),
            to_str(r.get("نام")),
            to_str(r.get("name")),
            to_str(r.get("desc")),
        ])
        txt = _digits_fa_to_en(_norm_ws(txt)).lower()
        return txt

    def row_price(r: Dict[str, Any]) -> Optional[float]:
        # ستون قیمت معمولاً "قیمت"
        p = to_float(r.get("قیمت"), None)
        if p is not None:
            return float(p)
        p2 = to_float(r.get("price"), None)
        return float(p2) if p2 is not None else None

    # امتیازدهی برای یافتن بهترین ردیف
    best = None
    best_score = -1

    # الگوی دقیق عدد ضخامت (مثلاً 6) با مرز
    pat = re.compile(rf"(?<!\d){t_int}(?!\d)")

    for r in rows:
        txt = row_text(r)
        if not txt:
            continue
        score = 0
        if pat.search(txt):
            score += 10
            if "میل" in txt or "mm" in txt:
                score += 5
            if "لیزر" in txt or "laser" in txt:
                score += 2

        # اگر ردیف خیلی دقیق نبود ولی اشاره‌ای داشت، کمتر امتیاز بده
        # (مثلاً "t6" یا "th=6")
        if score == 0:
            if f"t{t_int}" in txt or f"th={t_int}" in txt or f"th {t_int}" in txt:
                score = 6

        if score <= 0:
            continue

        p = row_price(r)
        if p is None or p <= 0:
            continue

        if score > best_score:
            best_score = score
            best = p

    if best is None:
        return None, "laser_thickness_not_found"

    return float(best), None


# =========================================================
# Convenience helpers (public-ish)
# =========================================================

def sheet_dataset_key() -> Optional[str]:
    return _resolve_sheet_dataset_key()


def laser_dataset_key() -> Optional[str]:
    return _resolve_laser_dataset_key()


def plate_bracket_dataset_key() -> Optional[str]:
    return _resolve_plate_bracket_dataset_key()


# =========================================================
# Public-ish helpers for plate_bracket module
# =========================================================

def load_plate_bracket_item(item_key: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    return _load_plate_bracket_item(item_key)


def sheet_price_per_kg_by_category(category: str) -> Tuple[Optional[float], Optional[str]]:
    return _find_sheet_price_per_kg_by_category(category)


def laser_unit_price_by_thickness_mm(thickness_mm: float) -> Tuple[Optional[float], Optional[str]]:
    return _find_laser_unit_price_by_thickness_mm(thickness_mm)
        