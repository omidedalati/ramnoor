# core/item_detail.py
# -*- coding: utf-8 -*-
# Popup: payload جزئیات آیتم (بدون Flask/Blueprint/side effects)
from __future__ import annotations

from typing import Any, Dict, Optional

from core.common import to_str, to_float
from core.keys import norm_item_key
from core.pipe import pipe_extract_spec_from_row


def _safe_str(v: Any) -> str:
    return to_str(v).strip()


def _safe_float(v: Any, default: Optional[float] = None) -> Optional[float]:
    x = to_float(v, default)
    try:
        if x is None:
            return None
        xf = float(x)
        return xf
    except Exception:
        return default


def _jsonable(v: Any) -> Any:
    if v is None:
        return None
    try:
        if hasattr(v, "isoformat"):
            return v.isoformat()
    except Exception:
        pass
    # numpy/pandas friendly without importing them
    try:
        tname = type(v).__name__.lower()
        if "int" in tname:
            return int(v)
        if "float" in tname:
            return float(v)
        if "bool" in tname:
            return bool(v)
    except Exception:
        pass
    return v


def _row_to_raw(row: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in (row or {}).items():
        out[_safe_str(k)] = _jsonable(v)
    return out


def _pick_unit_price(row: Dict[str, Any], meta: Dict[str, Any]) -> Optional[float]:
    price_cols = meta.get("price_cols", []) or []
    if not price_cols:
        return None
    col = price_cols[0]
    return _safe_float(row.get(col), None)


def _pick_price_per_kg(row: Dict[str, Any], meta: Dict[str, Any]) -> Optional[float]:
    # در دیتاست‌های وزنی معمولاً اولین ستون price_cols همان قیمت کیلو است
    price_cols = meta.get("price_cols", []) or []
    if price_cols:
        p = _safe_float(row.get(price_cols[0]), None)
        if p is not None:
            return p
    # fallbackهای رایج
    for c in ("قیمت_کیلو", "price_per_kg", "PricePerKg", "priceKg", "price/kg"):
        p = _safe_float(row.get(c), None)
        if p is not None:
            return p
    return None


def _pick_weight_per_m(row: Dict[str, Any], meta: Dict[str, Any]) -> Optional[float]:
    wpm_col = meta.get("weight_per_meter_col")
    if wpm_col:
        w = _safe_float(row.get(wpm_col), None)
        if w is not None:
            return w
    for c in ("وزن هر متر", "weight_per_m", "WeightPerM", "wpm", "kg/m"):
        w = _safe_float(row.get(c), None)
        if w is not None:
            return w
    return None


def _pick_category(row: Dict[str, Any], meta: Dict[str, Any]) -> str:
    cat_col = meta.get("category_col")
    if cat_col:
        s = _safe_str(row.get(cat_col))
        if s:
            return s
    # fallbackهای رایج
    for c in ("دسته ضخامت", "category", "Category", "کلاس", "گروه"):
        s = _safe_str(row.get(c))
        if s:
            return s
    return ""


def _pick_thickness_mm(row: Dict[str, Any], meta: Dict[str, Any]) -> Optional[float]:
    # در بعضی دیتاست‌ها ضخامت داریم
    for c in ("ضخامت", "thickness", "Thickness", "thickness_mm", "t", "T"):
        t = _safe_float(row.get(c), None)
        if t is not None and t > 0:
            return t
    return None


def build_item_detail_payload(
    dataset_key: str,
    row: Dict[str, Any],
    meta: Dict[str, Any],
) -> Dict[str, Any]:
    """
    خروجی استاندارد برای نمایش جزئیات آیتم در Popup/UI

    ✅ علاوه بر pipe، برای دیتاست‌های دیگر هم فیلدهای مهم را می‌دهد:
    - unit_price
    - price_per_kg (برای دیتاست‌های وزنی مثل sheet/paint/profile/pipe و ...)
    - weight_per_m (برای pipe/profile اگر وجود داشته باشد)
    - category (مثل دسته ضخامت)
    - plate_bracket: thickness/weight/dims/perimeter
    - عملیات‌ها: weight_piece_kg / global_price_per_kg (اگر در meta تعریف شده باشد)
    - raw: همه ستون‌ها (json-safe)
    """
    ds = (dataset_key or "").strip()

    key_col = _safe_str(meta.get("key_col"))
    name_col = _safe_str(meta.get("name_col"))

    raw_key = row.get(key_col) if key_col else row.get("item_key")
    raw_name = row.get(name_col) if name_col else row.get("item_name")

    item_key = norm_item_key(raw_key)
    item_name = _safe_str(raw_name) or item_key

    pricing_mode = meta.get("pricing_mode") or "per_row"
    price_cols = meta.get("price_cols", []) or []
    main_price_col = price_cols[0] if price_cols else None

    payload: Dict[str, Any] = {
        "ok": True,
        "dataset_key": ds,
        "item_key": item_key,
        "item_name": item_name,
        "meta": {
            "pricing_mode": pricing_mode,
            "price_col": main_price_col,
        },
        "unit_price": _pick_unit_price(row, meta),
        "raw": _row_to_raw(row),
    }

    # فیلدهای عمومی که در بسیاری از دیتاست‌ها لازم می‌شوند
    payload["category"] = _pick_category(row, meta) or None

    # دیتاست‌های وزنی: price_per_kg
    if ds in ("pipe", "profile", "sheet", "paint", "plastic_felt") or pricing_mode in ("by_thickness_category",):
        payload["price_per_kg"] = _pick_price_per_kg(row, meta)

    # دیتاست‌های متری: weight_per_m
    if ds in ("pipe", "profile"):
        payload["weight_per_m"] = _pick_weight_per_m(row, meta)

    # اگر خود دیتاست ضخامت دارد (صرفاً برای نمایش/راهنما)
    t = _pick_thickness_mm(row, meta)
    if t is not None:
        payload["thickness_mm"] = t

    # عملیات‌ها: وزن قطعه و قیمت سراسری هر کیلو (اگر تعریف شده باشد)
    weight_col = meta.get("weight_col")
    if weight_col:
        payload["weight_piece_kg"] = _safe_float(row.get(weight_col), 0.0) or 0.0

    gp_col = meta.get("global_price_col")
    if gp_col:
        payload["global_price_per_kg"] = _safe_float(row.get(gp_col), 0.0) or 0.0

    # Pipe-specific enrichment دقیق‌تر
    if ds == "pipe":
        spec = pipe_extract_spec_from_row(row, meta) or {}
        payload.update(
            {
                "category": spec.get("category") or payload.get("category"),
                "weight_per_m": spec.get("weight_per_m") if spec.get("weight_per_m") is not None else payload.get("weight_per_m"),
                "price_per_kg": spec.get("price_per_kg") if spec.get("price_per_kg") is not None else payload.get("price_per_kg"),
                "outer_d_mm": spec.get("outer_d_mm"),
                "thickness_mm": spec.get("thickness_mm") if spec.get("thickness_mm") is not None else payload.get("thickness_mm"),
                "size_text": spec.get("size_text"),
                "hover_text": spec.get("hover_text"),
                "allowed_ops": spec.get("allowed_ops"),
            }
        )

    # Plate/Bracket-specific enrichment
    if ds == "plate_bracket":
        tcol = meta.get("pb_thickness_col", "ضخامت")
        wcol = meta.get("pb_weight_col", "وزن")
        dcol = meta.get("pb_dims_col", "ابعاد")
        ccol = meta.get("pb_category_col", "دسته ضخامت")
        pcol = meta.get("pb_perimeter_col", "محیط")

        payload.update(
            {
                "thickness_mm": _safe_float(row.get(tcol), payload.get("thickness_mm")),
                "weight_kg": _safe_float(row.get(wcol), None),
                "dims_text": _safe_str(row.get(dcol)) or None,
                "thickness_category": _safe_str(row.get(ccol)) or None,
                "perimeter_mm": _safe_float(row.get(pcol), None),
            }
        )

    return payload
