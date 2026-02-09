# core/pipe.py
# -*- coding: utf-8 -*-
# منطق Pipe مستقل از Flask/Blueprint
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.common import to_str, to_float, round_f, normalize_item_key


# =========================================================
# Pipe rules (عملیات مجاز)
# =========================================================

def pipe_allowed_operations(outer_d_mm: Optional[float]) -> Dict[str, bool]:
    """
    قوانین شما:
      - OD < 200 => خم کاری
      - OD < 150 => فرفورژه
      - براکت برای همه
    """
    if outer_d_mm is None:
        return {"bend": False, "forging": False, "bracket": True}
    od = float(outer_d_mm)
    return {"bend": od < 200.0, "forging": od < 150.0, "bracket": True}


def pipe_validate_selected_operations(
    outer_d_mm: Optional[float],
    selected_ops: Dict[str, bool],
) -> Tuple[bool, List[str]]:
    """
    جلوگیری از انتخاب عملیات غیرمجاز.
    """
    allowed = pipe_allowed_operations(outer_d_mm)
    errors: List[str] = []

    for op, is_on in (selected_ops or {}).items():
        if not is_on:
            continue
        if op not in allowed:
            errors.append(f"عملیات ناشناخته: {op}")
            continue
        if not allowed[op]:
            errors.append(f"عملیات «{op}» برای این قطر مجاز نیست.")

    return (len(errors) == 0), errors


# =========================================================
# Pipe: نمایش و hover
# =========================================================

def pipe_build_size_text(
    outer_d_mm: Optional[float],
    thickness_mm: Optional[float],
    *,
    prefer_format: str = "od_x_t",  # "od_x_t" یا "od_t"
) -> str:
    """
    ساخت متن سایز قابل نمایش در لیست/هاور.
    مثال: 114×3 mm
    """
    if outer_d_mm is None and thickness_mm is None:
        return ""

    od = "" if outer_d_mm is None else str(round_f(outer_d_mm, 1)).rstrip("0").rstrip(".")
    th = "" if thickness_mm is None else str(round_f(thickness_mm, 1)).rstrip("0").rstrip(".")

    if prefer_format == "od_x_t":
        if od and th:
            return f"{od}×{th} mm"
        if od:
            return f"OD={od} mm"
        return f"T={th} mm"

    parts = []
    if od:
        parts.append(f"OD={od}mm")
    if th:
        parts.append(f"T={th}mm")
    return " | ".join(parts)


def pipe_build_hover_text(
    *,
    size_text: str,
    category: str,
    weight_per_m: Optional[float],
    price_per_kg: Optional[float],
) -> str:
    parts: List[str] = []
    if size_text:
        parts.append(size_text)
    if category:
        parts.append(f"دسته ضخامت: {category}")
    if weight_per_m is not None:
        parts.append(f"وزن هر متر: {round_f(weight_per_m, 3)} kg/m")
    if price_per_kg is not None:
        parts.append(f"قیمت کیلو: {round_f(price_per_kg, 0)}")
    return " | ".join([p for p in parts if p])


# =========================================================
# Pipe: استخراج spec قطعی از ردیف لوله
# =========================================================

def pipe_extract_spec_from_row(row: Dict[str, Any], meta: Dict[str, Any]) -> Dict[str, Any]:
    """
    سرستون‌های لوله (طبق فایل شما):
      نام کالا | كد كالا | ضخامت | دسته ضخامت | قطر خارجی | وزن هر متر | قیمت_کیلو | ...
    meta هم از FILES['pipe'] می‌آید.
    """
    key_col = meta.get("key_col", "كد كالا")
    name_col = meta.get("name_col", "نام کالا")

    item_key = normalize_item_key(row.get(key_col))
    item_name = to_str(row.get(name_col))

    thickness_mm = to_float(row.get("ضخامت"), None)
    category = to_str(row.get(meta.get("category_col", "دسته ضخامت")))
    outer_d_mm = to_float(row.get("قطر خارجی"), None)

    weight_per_m = to_float(row.get(meta.get("weight_per_meter_col", "وزن هر متر")), None)

    price_cols = meta.get("price_cols", []) or ["قیمت_کیلو"]
    price_col = price_cols[0] if price_cols else "قیمت_کیلو"
    price_per_kg = to_float(row.get(price_col), None)

    size_text = pipe_build_size_text(outer_d_mm, thickness_mm, prefer_format="od_x_t")
    hover_text = pipe_build_hover_text(
        size_text=size_text,
        category=category,
        weight_per_m=weight_per_m,
        price_per_kg=price_per_kg,
    )

    return {
        "dataset_key": "pipe",
        "item_key": item_key,
        "item_name": item_name,
        "category": category,
        "outer_d_mm": outer_d_mm,
        "thickness_mm": thickness_mm,
        "weight_per_m": weight_per_m,   # kg/m
        "price_per_kg": price_per_kg,   # ریال/kg
        "size_text": size_text,
        "hover_text": hover_text,
        "allowed_ops": pipe_allowed_operations(outer_d_mm),
        "raw": row,
        "meta": meta,
    }


# =========================================================
# Pipe: محاسبه وزن و قیمت بر اساس طول(mm) و تعداد
# =========================================================

def pipe_calc_weight_and_price(
    *,
    length_mm: Any,
    qty: Any,
    weight_per_m: Any,   # kg/m
    price_per_kg: Any,   # ریال/kg
    weight_round: int = 2,
    price_round: int = 0,
) -> Dict[str, Any]:
    """
    وزن = (طول_mm / 1000) * وزن_هر_متر * تعداد
    قیمت مواد = وزن * قیمت_کیلو
    """
    Lmm = to_float(length_mm, None)
    q = to_float(qty, 1.0) or 1.0
    wpm = to_float(weight_per_m, None)
    ppk = to_float(price_per_kg, None)

    if Lmm is None or Lmm <= 0:
        return {"ok": False, "error": "invalid_length"}
    if wpm is None or wpm <= 0:
        return {"ok": False, "error": "missing_weight_per_m"}

    if q <= 0:
        q = 1.0

    length_m = Lmm / 1000.0
    weight_kg = length_m * float(wpm) * float(q)
    weight_kg = round_f(weight_kg, weight_round)

    material_cost = None
    if ppk is not None and ppk >= 0 and weight_kg is not None:
        material_cost = round_f(weight_kg * float(ppk), price_round)

    return {
        "ok": True,
        "length_mm": Lmm,
        "length_m": round_f(length_m, 3),
        "qty": q,
        "weight_kg": weight_kg,
        "price_per_kg": ppk,
        "material_cost": material_cost,
    }


# =========================================================
# Pipe: ساخت ردیف اصلی
# =========================================================

def pipe_build_main_line(
    *,
    line_id: str,
    spec: Dict[str, Any],
    length_mm: Any,
    qty: Any,
    weight_round: int = 2,
    price_round: int = 0,
) -> Dict[str, Any]:
    calc = pipe_calc_weight_and_price(
        length_mm=length_mm,
        qty=qty,
        weight_per_m=spec.get("weight_per_m"),
        price_per_kg=spec.get("price_per_kg"),
        weight_round=weight_round,
        price_round=price_round,
    )

    return {
        "line_kind": "pipe",
        "line_id": line_id,

        "dataset_key": "pipe",
        "item_key": spec.get("item_key"),
        "item_name": spec.get("item_name"),

        "category": spec.get("category"),
        "size_text": spec.get("size_text"),
        "hover_text": spec.get("hover_text"),

        "qty": to_float(qty, 1.0) or 1.0,
        "length_mm": to_float(length_mm, None),

        "outer_d_mm": spec.get("outer_d_mm"),
        "thickness_mm": spec.get("thickness_mm"),
        "weight_per_m": spec.get("weight_per_m"),
        "price_per_kg": spec.get("price_per_kg"),

        "allowed_ops": spec.get("allowed_ops") or pipe_allowed_operations(spec.get("outer_d_mm")),

        "calc_ok": bool(calc.get("ok")),
        "calc_error": calc.get("error"),
        "weight_kg": calc.get("weight_kg") if calc.get("ok") else None,
        "material_cost": calc.get("material_cost") if calc.get("ok") else None,
    }


# =========================================================
# Pipe: ردیف‌های اجرت عملیات
# =========================================================

def pipe_build_operation_wage_lines(
    *,
    parent_line_id: str,
    outer_d_mm: Optional[float],
    qty: Any,
    selected_ops: Dict[str, bool],
    wages: Dict[str, Any],
    price_round: int = 0,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    ok, errs = pipe_validate_selected_operations(outer_d_mm, selected_ops)
    if not ok:
        return [], errs

    q = to_float(qty, 1.0) or 1.0
    if q <= 0:
        q = 1.0

    labels = {
        "bend": "اجرت خم‌کاری",
        "forging": "اجرت فرفورژه",
        "bracket": "اجرت براکت",
    }

    lines: List[Dict[str, Any]] = []
    for op, is_on in (selected_ops or {}).items():
        if not is_on:
            continue

        unit_wage = to_float((wages or {}).get(op), None)
        total_cost = None if unit_wage is None else round_f(unit_wage * q, price_round)

        lines.append({
            "line_kind": "wage",
            "parent_id": parent_line_id,
            "op_code": op,
            "label": labels.get(op, op),
            "qty": q,
            "unit_wage": unit_wage,
            "total_cost": total_cost,
        })

    return lines, []
