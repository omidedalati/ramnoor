# core/ring.py
# -*- coding: utf-8 -*-
# منطق Ring مستقل از Flask/Blueprint
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import math

from core.common import to_str, to_float, round_f, normalize_item_key


# =========================================================
# Ring constants / geometry helpers
# =========================================================

STEEL_DENSITY_SHEET_KG_M3 = 7900.0  # چگالی ورق 7.9 g/cm3


def _pi() -> float:
    return math.pi


def circle_perimeter_mm(d_mm: Optional[float]) -> float:
    d = to_float(d_mm, None)
    if d is None or d <= 0:
        return 0.0
    return float(_pi() * float(d))


# =========================================================
# Ring weight
# =========================================================

def ring_weight_kg(
    *,
    outer_d_mm: Any,
    inner_d_mm: Any,
    thickness_mm: Any,
    qty_sets: Any,
    weight_round: int = 2,
) -> Optional[float]:
    """
    وزن رینگ:
      هر ست = 2 رینگ
      area = pi*(r_out^2 - r_in^2)
      weight = area * thickness(m) * density * 2 * qty_sets
    """
    od = to_float(outer_d_mm, None)
    id_ = to_float(inner_d_mm, None)
    th = to_float(thickness_mm, None)
    qs = to_float(qty_sets, None)

    if od is None or id_ is None or th is None or qs is None:
        return None
    if od <= 0 or id_ <= 0 or th <= 0 or qs <= 0:
        return None
    if id_ >= od:
        return None

    r_out_m = (od / 1000.0) / 2.0
    r_in_m = (id_ / 1000.0) / 2.0
    th_m = th / 1000.0

    area_m2 = float(_pi() * (r_out_m * r_out_m - r_in_m * r_in_m))
    w_per_ring = area_m2 * th_m * STEEL_DENSITY_SHEET_KG_M3
    w_total = w_per_ring * 2.0 * float(qs)

    return round_f(w_total, weight_round)


# =========================================================
# ✅ Ring chain logic بین رینگ‌های متوالی (قانون شما)
# =========================================================

def ring_chain_laser_for_sequence(
    rings: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    قانون:
      - رینگ اول: برش بیرونی + داخلی
      - اگر OD رینگ i == ID رینگ قبلی => برش بیرونی رینگ i حذف می‌شود (فقط داخلی)
    خروجی:
      cut_outer, cut_inner(همیشه True), effective_lifts (2 یا 1), laser_path_mm_effective
    """
    out: List[Dict[str, Any]] = []
    prev_inner: Optional[float] = None

    for idx, r in enumerate(rings or []):
        od = to_float(r.get("outer_d_mm"), None)
        id_ = to_float(r.get("inner_d_mm"), None)

        if od is None or id_ is None or od <= 0 or id_ <= 0 or id_ >= od:
            rr = dict(r)
            rr.update({
                "cut_outer": None,
                "cut_inner": None,
                "effective_lifts": None,
                "laser_path_mm_effective": None,
                "chain_error": "invalid_ring_geometry",
            })
            out.append(rr)
            prev_inner = id_
            continue

        cut_inner = True
        cut_outer = True

        if idx > 0 and prev_inner is not None:
            if abs(float(od) - float(prev_inner)) < 1e-9:
                cut_outer = False

        path = 0.0
        if cut_outer:
            path += circle_perimeter_mm(od)
        if cut_inner:
            path += circle_perimeter_mm(id_)

        rr = dict(r)
        rr.update({
            "cut_outer": cut_outer,
            "cut_inner": cut_inner,
            "effective_lifts": 2.0 if cut_outer else 1.0,
            "laser_path_mm_effective": round_f(path, 2),
            "chain_error": None,
        })
        out.append(rr)
        prev_inner = id_

    return out


# =========================================================
# Laser rates
# =========================================================

def pick_laser_rates_from_rows(
    laser_rows: List[Dict[str, Any]],
    *,
    thickness_mm: Any,
    price_col: str = "قیمت",
    thickness_col: str = "ضخامت",
    param_col: str = "پارامتر",
) -> Dict[str, Any]:
    """
    دیتای لیزر:
      پارامتر = cost_per_mm  (ضخامت دارد)
      پارامتر = cost_per_lift (ضخامت خالی، ثابت)
    """
    th = to_float(thickness_mm, None)
    if th is None or th <= 0:
        return {"ok": False, "error": "invalid_thickness"}

    cpm_rows: List[Tuple[float, float]] = []  # (thickness, price)
    cpl_val: Optional[float] = None

    for r in (laser_rows or []):
        p = to_str(r.get(param_col)).strip().lower()
        price = to_float(r.get(price_col), None)

        if p == "cost_per_lift":
            if price is not None and price >= 0:
                cpl_val = float(price)
            continue

        if p == "cost_per_mm":
            t = to_float(r.get(thickness_col), None)
            if t is None or t <= 0:
                continue
            if price is None or price < 0:
                continue
            cpm_rows.append((float(t), float(price)))

    if not cpm_rows:
        return {"ok": False, "error": "missing_cost_per_mm"}
    if cpl_val is None:
        cpl_val = 0.0

    best_t = None
    best_p = None
    best_abs = None
    for t, p in cpm_rows:
        d = abs(t - float(th))
        if best_abs is None or d < best_abs:
            best_abs = d
            best_t = t
            best_p = p

    return {
        "ok": True,
        "cost_per_mm": best_p,
        "cost_per_lift": cpl_val,
        "picked_thickness_mm": best_t,
    }


# =========================================================
# Ring calc with chain-aware effective path/lifts
# =========================================================

def ring_calc_costs(
    *,
    outer_d_mm: Any,
    inner_d_mm: Any,
    thickness_mm: Any,
    qty_sets: Any,
    chain_mode: Any,
    lifts: Any,
    sheet_price_per_kg: Any,
    laser_rows: List[Dict[str, Any]],
    weight_round: int = 2,
    price_round: int = 0,
    laser_path_mm_effective: Optional[float] = None,
) -> Dict[str, Any]:
    """
    محاسبه جامع رینگ:
      - weight_kg
      - material_cost (ورق)
      - laser_path_mm
      - laser_cost (path + lift)
    """
    w = ring_weight_kg(
        outer_d_mm=outer_d_mm,
        inner_d_mm=inner_d_mm,
        thickness_mm=thickness_mm,
        qty_sets=qty_sets,
        weight_round=weight_round,
    )
    if w is None:
        return {"ok": False, "error": "invalid_ring_geometry_or_qty"}

    ppk = to_float(sheet_price_per_kg, None)
    if ppk is None or ppk < 0:
        return {"ok": False, "error": "missing_sheet_price_per_kg"}

    material_cost = round_f(float(w) * float(ppk), price_round)

    # مسیر برش
    if laser_path_mm_effective is not None:
        path = float(laser_path_mm_effective)
    else:
        # حالت ساده: همیشه outer+inner برای هر رینگ (قدیمی)
        od = to_float(outer_d_mm, None)
        id_ = to_float(inner_d_mm, None)
        qs = to_float(qty_sets, None)
        if od is None or id_ is None or qs is None or od <= 0 or id_ <= 0 or id_ >= od or qs <= 0:
            return {"ok": False, "error": "invalid_laser_path_inputs"}
        n = int(round(float(qs) * 2.0))
        path = float(n) * float(circle_perimeter_mm(od) + circle_perimeter_mm(id_))

    rate = pick_laser_rates_from_rows(laser_rows, thickness_mm=thickness_mm)
    if not rate.get("ok"):
        return {"ok": False, "error": rate.get("error", "laser_rate_failed")}

    cpm = float(rate["cost_per_mm"])
    cpl = float(rate["cost_per_lift"])

    lf = to_float(lifts, 1.0) or 1.0
    if lf < 0:
        lf = 0.0

    cost_path = float(path) * cpm
    cost_lift = float(lf) * cpl
    laser_cost = round_f(cost_path + cost_lift, price_round)

    return {
        "ok": True,
        "weight_kg": w,
        "sheet_price_per_kg": ppk,
        "material_cost": material_cost,
        "laser_path_mm": round_f(path, 2),
        "laser_cost": laser_cost,
        "laser_rate": {
            "cost_per_mm": cpm,
            "cost_per_lift": cpl,
            "picked_thickness_mm": rate.get("picked_thickness_mm"),
        },
        "lifts": lf,
    }


def ring_build_main_line(
    *,
    line_id: str,
    outer_d_mm: Any,
    inner_d_mm: Any,
    thickness_mm: Any,
    qty_sets: Any,
    chain_mode: Any = False,
    lifts: Any = 1,
    sheet_item_key: str = "",
    sheet_item_name: str = "",
    sheet_price_per_kg: Any = None,
    laser_rows: List[Dict[str, Any]],
    weight_round: int = 2,
    price_round: int = 0,
    laser_path_mm_effective: Optional[float] = None,
) -> Dict[str, Any]:
    calc = ring_calc_costs(
        outer_d_mm=outer_d_mm,
        inner_d_mm=inner_d_mm,
        thickness_mm=thickness_mm,
        qty_sets=qty_sets,
        chain_mode=chain_mode,
        lifts=lifts,
        sheet_price_per_kg=sheet_price_per_kg,
        laser_rows=laser_rows,
        weight_round=weight_round,
        price_round=price_round,
        laser_path_mm_effective=laser_path_mm_effective,
    )

    od = to_float(outer_d_mm, None)
    id_ = to_float(inner_d_mm, None)
    th = to_float(thickness_mm, None)
    qs = to_float(qty_sets, None)

    size_text = ""
    if od is not None and id_ is not None and th is not None:
        size_text = f"رینگ OD={round_f(od,1)} / ID={round_f(id_,1)} / T={round_f(th,1)} mm"

    hover_parts = []
    if sheet_item_name or sheet_item_key:
        hover_parts.append(f"ورق: {sheet_item_name or sheet_item_key}")
    if calc.get("ok"):
        hover_parts.append(f"وزن: {calc.get('weight_kg')} kg")
        hover_parts.append(f"لیزر: {calc.get('laser_cost')}")
    hover_text = " | ".join([p for p in hover_parts if p])

    return {
        "line_kind": "ring",
        "line_id": line_id,

        "item_name": "رینگ",
        "size_text": size_text,
        "hover_text": hover_text,

        "outer_d_mm": od,
        "inner_d_mm": id_,
        "thickness_mm": th,
        "qty_sets": qs,
        "qty_rings": None if qs is None else int(round(float(qs) * 2.0)),
        "chain_mode": bool(chain_mode),
        "lifts": to_float(lifts, 1.0) or 1.0,

        "sheet_item_key": normalize_item_key(sheet_item_key),
        "sheet_item_name": to_str(sheet_item_name),
        "sheet_price_per_kg": to_float(sheet_price_per_kg, None),

        "calc_ok": bool(calc.get("ok")),
        "calc_error": calc.get("error"),

        "weight_kg": calc.get("weight_kg") if calc.get("ok") else None,
        "material_cost": calc.get("material_cost") if calc.get("ok") else None,

        "laser_path_mm": calc.get("laser_path_mm") if calc.get("ok") else None,
        "laser_cost": calc.get("laser_cost") if calc.get("ok") else None,
        "laser_rate": calc.get("laser_rate") if calc.get("ok") else None,
    }


# =========================================================
# ✅ ساخت رینگ‌های خودکار از لوله‌ها (خام)
# =========================================================

def build_rings_from_pipe_sequence(
    pipe_lines: List[Dict[str, Any]],
    *,
    thickness_mm: Any,
    qty_sets: Any = 1,
) -> List[Dict[str, Any]]:
    """
    از روی ترتیب لوله‌ها، رینگ بین هر دو لوله‌ی پشت سرهم می‌سازد.
    خروجی: لیست ring-spec خام (بدون قیمت/لیزر)
    """
    th = to_float(thickness_mm, None)
    if th is None or th <= 0:
        return []

    qs = to_float(qty_sets, 1.0) or 1.0
    if qs <= 0:
        qs = 1.0

    pipes = [p for p in (pipe_lines or []) if to_str(p.get("line_kind")) == "pipe"]

    out: List[Dict[str, Any]] = []
    for i in range(len(pipes) - 1):
        a = pipes[i]
        b = pipes[i + 1]
        od_a = to_float(a.get("outer_d_mm"), None)
        od_b = to_float(b.get("outer_d_mm"), None)
        if od_a is None or od_b is None or od_a <= 0 or od_b <= 0:
            continue

        od = max(float(od_a), float(od_b))
        id_ = min(float(od_a), float(od_b))

        out.append({
            "outer_d_mm": od,
            "inner_d_mm": id_,
            "thickness_mm": th,
            "qty_sets": qs,
        })

    return out
