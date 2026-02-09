# core/custom_product_pricing.py
# -*- coding: utf-8 -*-
# Pricing engine for Custom Product (DB-backed) - NO Flask/Blueprint/side effects
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Set

from core.common import to_float, to_str, round_f
from core.admin_service import FILES, load_table
from core.keys import norm_item_key, keys_equivalent
from core.models import CustomProductSettings


# =========================================================
# Constants / configuration
# =========================================================

DEFAULT_STEEL_DENSITY = 7900.0  # kg/m3
SHEET_KINDS = {"ring", "gusset", "plate", "punch", "other"}

# conventional kind aliases (defensive)
_KIND_ALIASES = {
    "sheet_part": "sheet",
    "sheet_work": "sheet",
    "sheet": "sheet",
    "pipe": "pipe",
    "profile": "profile",
    "paint": "paint",
    "wage": "wage",
    "labor": "labor",
    "felt": "felt",
    "plastic": "plastic",
    "manual": "manual",
    "item": "item",
    "fixed": "fixed",
    "additional_item": "additional_item",
    "galv_transport": "galv_transport",
    "transport_to_galvanize": "galv_transport",
    "overhead": "overhead",  # informational: overhead computed separately
}

# for galvanize report titles
GALV_LINES = {
    "galv_2": "گالوانیزه ۲ میل",
    "galv_3": "گالوانیزه ۳ میل",
    "galv_4": "گالوانیزه ۴ میل",
    "galv_transport": "حمل تا گالوانیزه",
}


@dataclass
class Totals:
    # base (= everything except overhead & galvanize group & additional items)
    subtotal_before_overhead: float = 0.0

    # additional items (excluded from overhead base)
    additional_items_total: float = 0.0

    # overhead
    overhead_percent: float = 0.0
    overhead_amount: float = 0.0

    # galvanize group total (excluded from overhead)
    galvanize_total: float = 0.0

    # grand
    grand_total: float = 0.0

    # weights
    total_weight_kg: float = 0.0

    # breakdowns (useful for UI)
    sum_materials: float = 0.0   # item/profile/pipe/sheet/paint/manual ...
    sum_wages: float = 0.0       # wage lines (attached to pipe) + any explicit wage kind
    sum_sheet_material: float = 0.0
    sum_laser: float = 0.0
    sum_labor: float = 0.0
    sum_felt: float = 0.0
    sum_plastic: float = 0.0

    sheet_weight_kg: float = 0.0

    # supervisor pricing (optional)
    margin_json: Optional[Dict[str, Any]] = None
    profit_total: float = 0.0
    weight_obligation: float = 0.0
    weight_obligation_markup: float = 0.0
    market_diff: float = 0.0
    dollar_rate: float = 0.0
    invoice_total: float = 0.0


# =========================================================
# Dataset helpers
# =========================================================

def _get_dataset_price_col(meta: Dict[str, Any]) -> Optional[str]:
    cols = meta.get("price_cols") or []
    if isinstance(cols, (list, tuple)) and cols:
        c0 = to_str(cols[0])
        return c0 or None
    return None


def _get_dataset_wpm_col(meta: Dict[str, Any]) -> Optional[str]:
    c = to_str(meta.get("weight_per_meter_col"))
    return c or None


def _get_dataset_key_col(meta: Dict[str, Any]) -> str:
    return to_str(meta.get("key_col")) or "كد كالا"


def _get_dataset_name_col(meta: Dict[str, Any]) -> str:
    return to_str(meta.get("name_col")) or "نام کالا"


def _find_row(df, meta: Dict[str, Any], item_key: str, item_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if df is None or df.empty:
        return None

    key_col = _get_dataset_key_col(meta)
    needle = to_str(item_key).strip()
    if needle and key_col in df.columns:
        # 1) exact match on string
        try:
            s = df[key_col].astype(str).str.strip()
            mask = s == needle
            if mask.any():
                return df.loc[mask].iloc[0].to_dict()
        except Exception:
            pass

        # 2) normalized numeric key equivalence
        try:
            needle_norm = norm_item_key(needle)
            for _, row in df.iterrows():
                if keys_equivalent(row.get(key_col), needle_norm):
                    return row.to_dict()
        except Exception:
            pass

    # 3) fallback: match by name column (when item_key is actually a name)
    try:
        name_col = _get_dataset_name_col(meta)
        if name_col in df.columns:
            name_needles = [needle, to_str(item_name).strip()]
            name_needles = [n for n in name_needles if n]
            if name_needles:
                s = df[name_col].astype(str).str.strip()
                for n in name_needles:
                    mask = s == n
                    if mask.any():
                        return df.loc[mask].iloc[0].to_dict()
    except Exception:
        pass

    return None


def _row_price_per_kg_from_dataset(row: Dict[str, Any], meta: Dict[str, Any]) -> float:
    # operation datasets (extrude/casting/kesheshi) use weight * price_per_kg + wage
    weight_col = to_str(meta.get("weight_col"))
    global_price_col = to_str(meta.get("global_price_col"))
    if weight_col and global_price_col:
        try:
            w = to_float(row.get(weight_col), 0.0) or 0.0
            g = to_float(row.get(global_price_col), 0.0) or 0.0
            wage = 0.0
            price_cols = meta.get("price_cols") or []
            if isinstance(price_cols, (list, tuple)) and price_cols:
                for col in price_cols:
                    if to_str(col) != global_price_col:
                        wage = to_float(row.get(col), 0.0) or 0.0
                        break
            total = (w * g) + wage
            return max(0.0, float(total))
        except Exception:
            pass

    pcol = _get_dataset_price_col(meta)
    if pcol:
        v = to_float(row.get(pcol), 0.0) or 0.0
        return max(0.0, float(v))

    # fallback common names
    for k in ("قیمت_کیلو", "price_per_kg", "pricePerKg", "unit_price", "قیمت"):
        v = to_float(row.get(k), None)
        if v is not None and v >= 0:
            return float(v)
    return 0.0


def _row_weight_per_m_from_dataset(row: Dict[str, Any], meta: Dict[str, Any]) -> float:
    wpm_col = _get_dataset_wpm_col(meta)
    if wpm_col:
        v = to_float(row.get(wpm_col), 0.0) or 0.0
        return max(0.0, float(v))

    for k in ("وزن هر متر", "weight_per_m", "wpm", "kg_per_m"):
        v = to_float(row.get(k), None)
        if v is not None and v > 0:
            return float(v)
    return 0.0


def _row_piece_weight_from_dataset(row: Dict[str, Any], meta: Dict[str, Any]) -> float:
    weight_col = to_str(meta.get("weight_col"))
    if weight_col:
        v = to_float(row.get(weight_col), None)
        if v is not None and v > 0:
            return float(v)

    for k in ("وزن قطعه", "وزن گرده", "weight_kg", "weight", "kg"):
        v = to_float(row.get(k), None)
        if v is not None and v > 0:
            return float(v)
    return 0.0


# =========================================================
# Core calculations
# =========================================================

def _clamp_percent(p: float) -> float:
    try:
        p = float(p)
    except Exception:
        return 0.0
    if p < 0:
        return 0.0
    if p > 100:
        return 100.0
    return p


def _sheet_weight_kg(
    *,
    length_mm: float,
    width_mm: float,
    thickness_mm: float,
    qty: float,
    density_kg_m3: float,
) -> float:
    if length_mm <= 0 or width_mm <= 0 or thickness_mm <= 0 or qty <= 0:
        return 0.0
    L = length_mm / 1000.0
    W = width_mm / 1000.0
    T = thickness_mm / 1000.0
    vol_m3 = L * W * T
    return max(0.0, float(vol_m3 * density_kg_m3 * qty))


def _pipe_or_profile_weight_kg(*, length_mm: float, weight_per_m: float, qty: float) -> float:
    if length_mm <= 0 or weight_per_m <= 0 or qty <= 0:
        return 0.0
    return max(0.0, float((length_mm / 1000.0) * weight_per_m * qty))


def _cost_weighted(*, weight_kg: float, price_per_kg: float) -> float:
    if weight_kg <= 0 or price_per_kg <= 0:
        return 0.0
    return max(0.0, float(weight_kg * price_per_kg))


def _cost_unit(*, qty: float, unit_price: float) -> float:
    if qty <= 0 or unit_price <= 0:
        return 0.0
    return max(0.0, float(qty * unit_price))


def _norm_mm_key(v: Any) -> Optional[str]:
    x = to_float(v, None)
    if x is None or x <= 0:
        return None
    try:
        return str(int(float(x)))
    except Exception:
        return None


def _laser_cost_for_sheet_line(
    *,
    qty: float,
    laser_lifts: float,
    laser_meters: float,
    thickness_mm: float,
    settings: CustomProductSettings,
) -> Tuple[float, float, float, float, float]:
    """
    Returns:
      (laser_total, lift_cost, meter_cost, lift_fee, meter_fee_effective)
    """
    if qty <= 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    lifts = max(0.0, float(laser_lifts or 0.0))
    meters = max(0.0, float(laser_meters or 0.0))

    lift_fee = max(0.0, float(settings.laser_lift_fee or 0.0))
    meter_fee = max(0.0, float(settings.get_laser_meter_fee(thickness_mm) or 0.0))

    lift_cost = qty * lifts * lift_fee
    meter_cost = qty * meters * meter_fee
    total = lift_cost + meter_cost
    return max(0.0, float(total)), max(0.0, float(lift_cost)), max(0.0, float(meter_cost)), lift_fee, meter_fee


# =========================================================
# Kind inference (important for robustness with UI payloads)
# =========================================================

def _infer_kind(raw_kind: str, dataset_key: str, ln: Dict[str, Any]) -> str:
    k = to_str(raw_kind).strip().lower()
    k = _KIND_ALIASES.get(k, k)

    if k:
        return k

    dk = to_str(dataset_key).strip().lower()
    # If user didn't set line_kind, infer based on dataset
    if dk in ("pipe",):
        return "pipe"
    if dk in ("profile",):
        return "profile"
    if dk in ("sheet",):
        # UI uses sheet_part => treat as sheet when missing
        # but if looks like sheet_part structure, still "sheet"
        return "sheet"
    if dk in ("paint",):
        return "paint"

    # if looks like wage line
    if to_str(ln.get("parent_id")) and (to_float(ln.get("unit_wage"), None) is not None):
        return "wage"

    # default generic item
    return "item"


def _pick_line_key(ln: Dict[str, Any]) -> str:
    return to_str(ln.get("line_key") or ln.get("line_id") or ln.get("id") or "")


def _pick_qty(ln: Dict[str, Any]) -> float:
    q = to_float(ln.get("qty"), 0.0) or 0.0
    if q < 0:
        q = 0.0
    return float(q)


# =========================================================
# Public API
# =========================================================

def compute_pricing(
    *,
    bom_lines: List[Dict[str, Any]],
    settings: CustomProductSettings,
    include_galvanize: bool,
    overhead_percent: float,
    galvanize_selected_line_keys: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Output is JSON-ready.

    Key rules:
      - Overhead applies ONLY on subtotal_before_overhead.
      - Galvanize is excluded from overhead base and added after overhead.
      - Felt: qty is kg, price from settings.
      - Plastic: if explicit plastic line exists => direct (kg*price).
                else auto-plastic = 0.8 * felt_kg * plastic_price_per_kg
      - Labor: qty is hours, rate from settings.
      - Pipe/Profile: weight = (length_mm/1000) * weight_per_m * qty; cost = weight * price_per_kg
      - Paint: weight(kg) * price_per_kg (from dataset or line)
      - Sheet: weight from (L*W*T*density*qty) and material = weight * price_per_kg; plus laser from settings.
      - Wage: (parent.qty * unit_wage) where parent_id matches a pipe line.

    Notes:
      - Supports UI naming variants:
        sheet_len_mm / sheet_w_mm / thickness_mm / price_per_kg / laser_lifts / laser_meters
      - If galvanize_selected_line_keys is empty and include_galvanize=True, it falls back to "all eligible steel lines".
    """
    lines = bom_lines or []
    selected_in = set(to_str(x) for x in (galvanize_selected_line_keys or []) if to_str(x))
    explicit_plastic_exists = any(_infer_kind(ln.get("line_kind", ""), ln.get("dataset_key", ""), ln) == "plastic" for ln in lines)

    density = to_float(getattr(settings, "steel_density_kg_m3", None), None)
    if density is None or density <= 0:
        density = DEFAULT_STEEL_DENSITY

    overhead_p = _clamp_percent(to_float(overhead_percent, 0.0) or 0.0)

    totals = Totals(overhead_percent=float(overhead_p))
    computed: List[Dict[str, Any]] = []

    # caches for datasets
    ds_cache: Dict[str, Tuple[Any, Dict[str, Any]]] = {}

    def get_ds(dk: str):
        dk = to_str(dk).strip()
        if not dk or dk not in FILES:
            return None, None
        if dk in ds_cache:
            return ds_cache[dk]
        df, meta = load_table(dk)
        ds_cache[dk] = (df, meta)
        return df, meta

    # index parents for wage lines
    by_line_key: Dict[str, Dict[str, Any]] = {}
    for ln in lines:
        if isinstance(ln, dict):
            lk = _pick_line_key(ln)
            if lk:
                by_line_key[lk] = ln

    # galvanize accumulation (2/3/4)
    galv_weight_by_th: Dict[str, float] = {"2": 0.0, "3": 0.0, "4": 0.0}

    # If include_galvanize and selection not provided => select all eligible
    def eligible_for_galv(kind: str, ln: Dict[str, Any]) -> bool:
        if kind not in ("pipe", "profile", "sheet"):
            return False
        th = to_float(ln.get("thickness_mm"), None)
        if th is None:
            # sometimes pipe thickness lives in payload
            th = to_float(ln.get("thickness"), None)
        thk = _norm_mm_key(th)
        return thk in ("2", "3", "4")

    if include_galvanize and not selected_in:
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            kind = _infer_kind(ln.get("line_kind", ""), ln.get("dataset_key", ""), ln)
            lk = _pick_line_key(ln)
            if lk and eligible_for_galv(kind, ln):
                selected_in.add(lk)

    # helper: add galvanize weight by thickness
    def add_galv_weight(line_key: str, thickness_mm: float, weight_kg: float) -> None:
        if not include_galvanize:
            return
        if not line_key or (line_key not in selected_in):
            return
        thk = _norm_mm_key(thickness_mm)
        if thk in ("2", "3", "4"):
            galv_weight_by_th[thk] += max(0.0, float(weight_kg))

    # Track felt kg for auto plastic
    felt_kg_total_for_auto_plastic = 0.0

    # =========================================================
    # Main loop
    # =========================================================
    for ln in lines:
        if not isinstance(ln, dict):
            continue

        line_key = _pick_line_key(ln)
        dataset_key = to_str(ln.get("dataset_key") or "")
        item_key = to_str(ln.get("item_key") or "")

        kind = _infer_kind(ln.get("line_kind", ""), dataset_key, ln)

        # Informational lines not directly costed here
        if kind == "overhead":
            # overhead is computed globally; keep for transparency but do not add to totals
            computed.append({
                "line_key": line_key,
                "line_kind": "overhead",
                "title": to_str(ln.get("title") or ln.get("item_name") or "سربار"),
                "description": "محاسبه سربار در جمع‌بندی انجام می‌شود.",
                "qty": _pick_qty(ln),
                "unit": to_str(ln.get("unit") or ""),
                "unit_price": 0.0,
                "weight_kg": 0.0,
                "line_total": 0.0,
                "notes": ["ignored_in_line_totals"],
            })
            continue

        item_name = to_str(ln.get("item_name") or ln.get("name") or "")
        title = to_str(ln.get("title") or item_name or "")
        desc = to_str(ln.get("description") or ln.get("desc") or ln.get("desc_text") or "")

        qty = _pick_qty(ln)

        # fields with aliases (UI variants)
        length_mm = to_float(ln.get("length_mm"), None)
        width_mm = to_float(ln.get("width_mm"), None)
        thickness_mm = to_float(ln.get("thickness_mm"), None)

        # sheet UI variant keys:
        if length_mm is None:
            length_mm = to_float(ln.get("sheet_len_mm"), None)
        if width_mm is None:
            width_mm = to_float(ln.get("sheet_w_mm"), None)

        # prices / weights
        unit_price = to_float(ln.get("unit_price"), None)
        weight_kg_in = to_float(ln.get("weight_kg"), None)

        weight_per_m = to_float(ln.get("weight_per_m"), None)
        price_per_kg = to_float(ln.get("price_per_kg"), None)

        # wage-specific fields (UI wage lines)
        unit_wage = to_float(ln.get("unit_wage"), None)
        parent_id = to_str(ln.get("parent_id") or "")

        # laser
        laser_lifts = to_float(ln.get("laser_lifts"), None)
        laser_meters = to_float(ln.get("laser_meters"), None)

        # sheet kind
        sheet_kind = to_str(ln.get("sheet_kind") or ln.get("part_type") or "").lower()
        if sheet_kind and sheet_kind not in SHEET_KINDS:
            sheet_kind = "other"

        computed_line: Dict[str, Any] = {
            "line_key": line_key,
            "line_kind": kind,
            "dataset_key": dataset_key,
            "item_key": item_key,
            "title": title,
            "description": desc,
            "qty": qty,
            "unit": to_str(ln.get("unit") or ""),
            "unit_price": 0.0,
            "weight_kg": 0.0,
            "line_total": 0.0,
            "notes": [],
        }

        # ---------------------------------------------------------
        # Wage: cost = parent.qty * unit_wage
        # ---------------------------------------------------------
        if kind == "wage":
            if not parent_id:
                computed_line["notes"].append("missing_parent_id")
                computed.append(computed_line)
                continue

            parent = by_line_key.get(parent_id)
            if not parent:
                computed_line["notes"].append("parent_not_found")
                computed.append(computed_line)
                continue

            parent_qty = to_float(parent.get("qty"), 0.0) or 0.0
            if parent_qty < 0:
                parent_qty = 0.0

            uw = max(0.0, float(unit_wage or 0.0))
            cost = _cost_unit(qty=parent_qty, unit_price=uw)

            computed_line["unit"] = computed_line["unit"] or "pc"
            computed_line["unit_price"] = uw
            computed_line["qty"] = parent_qty
            computed_line["line_total"] = cost
            computed_line["notes"].append("qty_from_parent")
            totals.subtotal_before_overhead += cost
            totals.sum_wages += cost
            computed.append(computed_line)
            continue

        # ---------------------------------------------------------
        # Labor: qty=hours, rate from settings
        # ---------------------------------------------------------
        if kind == "labor":
            hr = qty
            rate = max(0.0, float(settings.labor_price_per_hour or 0.0))
            cost = _cost_unit(qty=hr, unit_price=rate)

            computed_line["unit"] = computed_line["unit"] or "hour"
            computed_line["unit_price"] = rate
            computed_line["line_total"] = cost

            totals.subtotal_before_overhead += cost
            totals.sum_labor += cost
            computed.append(computed_line)
            continue

        # ---------------------------------------------------------
        # Felt: qty=kg, rate from settings
        # ---------------------------------------------------------
        if kind == "felt":
            kg = max(0.0, float(qty))
            rate = max(0.0, float(settings.felt_price_per_kg or 0.0))
            cost = _cost_unit(qty=kg, unit_price=rate)

            computed_line["unit"] = computed_line["unit"] or "kg"
            computed_line["unit_price"] = rate
            computed_line["weight_kg"] = kg
            computed_line["qty"] = kg
            computed_line["line_total"] = cost

            totals.subtotal_before_overhead += cost
            totals.sum_felt += cost
            totals.sum_materials += cost
            totals.total_weight_kg += kg
            computed.append(computed_line)

            felt_kg_total_for_auto_plastic += kg
            continue

        # ---------------------------------------------------------
        # Plastic: direct kg*rate (if explicitly present)
        # ---------------------------------------------------------
        if kind == "plastic":
            kg = max(0.0, float(qty))
            rate = max(0.0, float(settings.plastic_price_per_kg or 0.0))
            cost = _cost_unit(qty=kg, unit_price=rate)

            computed_line["unit"] = computed_line["unit"] or "kg"
            computed_line["unit_price"] = rate
            computed_line["weight_kg"] = kg
            computed_line["qty"] = kg
            computed_line["line_total"] = cost

            totals.subtotal_before_overhead += cost
            totals.sum_plastic += cost
            totals.sum_materials += cost
            totals.total_weight_kg += kg
            computed.append(computed_line)
            continue

        # ---------------------------------------------------------
        # Paint: cost = weight(kg) * price/kg (dataset or line)
        # ---------------------------------------------------------
        if kind == "paint":
            w = weight_kg_in
            if w is None or w <= 0:
                # allow qty represent kg
                w = qty
            w = max(0.0, float(w))

            ppk = price_per_kg
            if ppk is None or ppk <= 0:
                # try dataset lookup
                lookup_key = item_key or item_name
                if dataset_key and lookup_key and dataset_key in FILES:
                    df, meta = get_ds(dataset_key)
                    if df is not None and meta is not None:
                        row = _find_row(df, meta, lookup_key, item_name)
                        if row:
                            ppk = _row_price_per_kg_from_dataset(row, meta)
            ppk = max(0.0, float(ppk or 0.0))

            cost = _cost_weighted(weight_kg=w, price_per_kg=ppk)

            computed_line["unit"] = computed_line["unit"] or "kg"
            computed_line["qty"] = w
            computed_line["weight_kg"] = w
            computed_line["unit_price"] = ppk
            computed_line["line_total"] = cost

            totals.subtotal_before_overhead += cost
            totals.sum_materials += cost
            totals.total_weight_kg += w
            computed.append(computed_line)
            continue

        # ---------------------------------------------------------
        # Pipe / Profile: weight by length*wpm*qty, cost by weight*ppk
        # ---------------------------------------------------------
        if kind in ("pipe", "profile"):
            Lmm = max(0.0, float(to_float(length_mm, 0.0) or 0.0))

            wpm = weight_per_m
            ppk = price_per_kg

            # try dataset lookup if missing
            lookup_key = item_key or item_name
            if ((wpm is None or wpm <= 0) or (ppk is None or ppk <= 0)) and dataset_key and lookup_key and dataset_key in FILES:
                df, meta = get_ds(dataset_key)
                if df is not None and meta is not None:
                    row = _find_row(df, meta, lookup_key, item_name)
                    if row:
                        if wpm is None or wpm <= 0:
                            wpm = _row_weight_per_m_from_dataset(row, meta)
                        if ppk is None or ppk <= 0:
                            ppk = _row_price_per_kg_from_dataset(row, meta)

            wpm = max(0.0, float(wpm or 0.0))
            ppk = max(0.0, float(ppk or 0.0))

            # Extract forming coefficient (backward compatible: old lines without ops/wages will use 1.0)
            ops = ln.get("ops", {})
            wages = ln.get("wages", {})
            forming_enabled = ops.get("forming", False)
            forming_coefficient = max(1.0, float(wages.get("forming", 1.0))) if forming_enabled else 1.0
            ppk_adjusted = ppk * forming_coefficient

            w = _pipe_or_profile_weight_kg(length_mm=Lmm, weight_per_m=wpm, qty=qty)
            cost = _cost_weighted(weight_kg=w, price_per_kg=ppk_adjusted)

            computed_line["unit"] = computed_line["unit"] or "m"
            computed_line["weight_kg"] = w
            computed_line["unit_price"] = ppk_adjusted  # meaning: price/kg (with forming coefficient applied)
            computed_line["line_total"] = cost
            computed_line["notes"].append("weighted_by_length_mm_x_wpm_x_qty")
            if forming_enabled:
                computed_line["notes"].append(f"forming_coefficient_{forming_coefficient:.2f}")

            totals.subtotal_before_overhead += cost
            totals.sum_materials += cost
            totals.total_weight_kg += w
            computed.append(computed_line)

            add_galv_weight(line_key, float(to_float(thickness_mm, 0.0) or 0.0), w)
            continue

        # ---------------------------------------------------------
        # Sheet: weight by dims/thickness/density, cost material + laser
        # ---------------------------------------------------------
        if kind == "sheet":
            Lmm = max(0.0, float(to_float(length_mm, 0.0) or 0.0))
            Wmm = max(0.0, float(to_float(width_mm, 0.0) or 0.0))
            Thmm = max(0.0, float(to_float(thickness_mm, 0.0) or 0.0))

            # price/kg from:
            # 1) line.price_per_kg
            # 2) line.unit_price (some UIs store price/kg here)
            # 3) dataset lookup
            ppk = price_per_kg
            if ppk is None or ppk <= 0:
                if unit_price is not None and unit_price > 0:
                    ppk = unit_price
                else:
                    lookup_key = item_key or item_name
                    if dataset_key and lookup_key and dataset_key in FILES:
                        df, meta = get_ds(dataset_key)
                        if df is not None and meta is not None:
                            row = _find_row(df, meta, lookup_key, item_name)
                            if row:
                                ppk = _row_price_per_kg_from_dataset(row, meta)

            ppk = max(0.0, float(ppk or 0.0))

            w = _sheet_weight_kg(
                length_mm=Lmm,
                width_mm=Wmm,
                thickness_mm=Thmm,
                qty=qty,
                density_kg_m3=float(density),
            )
            mat_cost = _cost_weighted(weight_kg=w, price_per_kg=ppk)

            lifts = max(0.0, float(laser_lifts or 0.0))
            meters = max(0.0, float(laser_meters or 0.0))
            laser_total, lift_cost, meter_cost, lift_fee, meter_fee = _laser_cost_for_sheet_line(
                qty=qty,
                laser_lifts=lifts,
                laser_meters=meters,
                thickness_mm=Thmm,
                settings=settings,
            )

            total_cost = mat_cost + laser_total

            computed_line["unit"] = computed_line["unit"] or "pc"
            computed_line["weight_kg"] = w
            computed_line["unit_price"] = ppk  # meaning: price/kg
            computed_line["line_total"] = total_cost
            computed_line["notes"].append("sheet_weight_from_dims_thickness_density")
            if sheet_kind:
                computed_line["notes"].append(f"sheet_kind:{sheet_kind}")

            computed_line["computed"] = {
                "density_kg_m3": float(density),
                "sheet_weight_kg": w,
                "sheet_material_cost": mat_cost,
                "laser_total": laser_total,
                "laser_breakdown": {
                    "lift_cost": lift_cost,
                    "meter_cost": meter_cost,
                    "lift_fee": lift_fee,
                    "meter_fee_effective": meter_fee,
                    "lifts": lifts,
                    "meters": meters,
                },
            }

            totals.subtotal_before_overhead += total_cost
            totals.sum_materials += total_cost
            totals.sum_sheet_material += mat_cost
            totals.sum_laser += laser_total
            totals.total_weight_kg += w
            totals.sheet_weight_kg += w

            computed.append(computed_line)

            add_galv_weight(line_key, Thmm, w)
            continue

        # ---------------------------------------------------------
        # Default / item / manual / fixed: qty * unit_price
        # Additional items are excluded from overhead base calculation
        # If the line references a dataset item, prefer dataset price when available
        # (this ensures recompute reacts to dataset updates even if a stale unit_price
        # is present on the line).
        # ---------------------------------------------------------
        up = to_float(unit_price, 0.0) or 0.0

        # Try dataset lookup for item price regardless of existing unit_price
        # when dataset_key/item_key provided. Use dataset value only when > 0.
        ds_row = None
        ds_meta = None
        try:
            lookup_key = item_key or item_name
            if dataset_key and lookup_key and dataset_key in FILES:
                df, meta = get_ds(dataset_key)
                if df is not None and meta is not None:
                    row = _find_row(df, meta, lookup_key, item_name)
                    if row:
                        ds_row = row
                        ds_meta = meta
                        ds_price = _row_price_per_kg_from_dataset(row, meta)
                        if ds_price and float(ds_price) > 0:
                            up = float(ds_price)
        except Exception:
            pass

        up = max(0.0, float(up))
        cost = _cost_unit(qty=qty, unit_price=up)

        w_in = max(0.0, float(weight_kg_in or 0.0))
        if w_in <= 0.0 and ds_row and ds_meta:
            piece_w = _row_piece_weight_from_dataset(ds_row, ds_meta)
            if piece_w > 0.0:
                w_in = max(0.0, float(qty)) * piece_w
                computed_line["notes"].append("weight_from_dataset_weight_col_x_qty")

        computed_line["unit_price"] = up
        computed_line["weight_kg"] = w_in
        computed_line["line_total"] = cost

        # Separate additional items from overhead base
        if kind == "additional_item":
            totals.additional_items_total += cost
            computed_line["notes"].append("excluded_from_overhead_base")
        else:
            totals.subtotal_before_overhead += cost
        
        totals.sum_materials += cost
        totals.total_weight_kg += w_in
        computed.append(computed_line)

    # =========================================================
    # Auto plastic from felt (only if no explicit plastic line)
    # =========================================================
    if felt_kg_total_for_auto_plastic > 0 and (not explicit_plastic_exists):
        plastic_rate = max(0.0, float(settings.plastic_price_per_kg or 0.0))
        plastic_kg = 0.8 * max(0.0, float(felt_kg_total_for_auto_plastic))
        plastic_cost = _cost_unit(qty=plastic_kg, unit_price=plastic_rate)

        computed.append({
            "line_key": "plastic_auto_from_felt",
            "line_kind": "plastic",
            "dataset_key": "",
            "item_key": "",
            "title": "پلاستیک",
            "description": "۰.۸ × مجموع کیلو مصرفی نمد (Auto)",
            "qty": plastic_kg,
            "unit": "kg",
            "unit_price": plastic_rate,
            "weight_kg": plastic_kg,
            "line_total": plastic_cost,
            "notes": ["auto_from_felt"],
        })
        totals.subtotal_before_overhead += plastic_cost
        totals.sum_materials += plastic_cost
        totals.sum_plastic += plastic_cost
        totals.total_weight_kg += plastic_kg

    # =========================================================
    # Galvanize block (excluded from overhead)
    # =========================================================
    galvanize_detail: Dict[str, Any] = {
        "enabled": bool(include_galvanize),
        "selected_line_keys": sorted(list(selected_in)),
        "weights_by_thickness_mm": dict(galv_weight_by_th),
        "price_per_kg_by_thickness_mm": (settings.galvanize_price_per_kg_by_thickness_mm or {}),
        "transport_default": float(settings.transport_to_galvanize_default or 0.0),
        "lines": [],
        "total": 0.0,
    }

    galv_total = 0.0
    if include_galvanize:
        # 2/3/4 mm
        for th in ("2", "3", "4"):
            w = max(0.0, float(galv_weight_by_th.get(th, 0.0)))
            rate = 0.0
            try:
                rate = float((settings.galvanize_price_per_kg_by_thickness_mm or {}).get(th, 0.0) or 0.0)
            except Exception:
                rate = 0.0
            rate = max(0.0, rate)

            cost = _cost_weighted(weight_kg=w, price_per_kg=rate)
            galv_total += cost

            galvanize_detail["lines"].append({
                "code": f"galv_{th}",
                "title": GALV_LINES.get(f"galv_{th}", f"گالوانیزه {th} میل"),
                "thickness_mm": int(th),
                "weight_kg": w,
                "unit_price": rate,
                "line_total": cost,
            })

        # transport:
        # If there is an explicit galv_transport line in BOM, use it; otherwise settings default.
        explicit_transport_cost = None
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            k = _infer_kind(ln.get("line_kind", ""), ln.get("dataset_key", ""), ln)
            if k == "galv_transport":
                q = to_float(ln.get("qty"), 1.0) or 1.0
                up = to_float(ln.get("unit_price"), 0.0) or 0.0
                q = max(0.0, float(q))
                up = max(0.0, float(up))
                explicit_transport_cost = _cost_unit(qty=q, unit_price=up)
                break

        transport_cost = float(explicit_transport_cost) if explicit_transport_cost is not None else max(0.0, float(settings.transport_to_galvanize_default or 0.0))
        if transport_cost > 0:
            galv_total += transport_cost
            galvanize_detail["lines"].append({
                "code": "galv_transport",
                "title": GALV_LINES.get("galv_transport", "حمل تا گالوانیزه"),
                "weight_kg": 0.0,
                "unit_price": transport_cost,  # lump sum
                "line_total": transport_cost,
                "lump_sum": True,
            })

    galvanize_detail["total"] = float(galv_total)
    totals.galvanize_total = float(galv_total)

    # =========================================================
    # Overhead (excludes galvanize & additional items)
    # =========================================================
    base_for_overhead = max(0.0, float(totals.subtotal_before_overhead))
    overhead_amount = (base_for_overhead * float(overhead_p) / 100.0) if overhead_p > 0 else 0.0
    totals.overhead_amount = float(overhead_amount)

    # Grand total = base + overhead + galvanize + additional items
    totals.grand_total = float(base_for_overhead + totals.overhead_amount + totals.galvanize_total + totals.additional_items_total)

    # =========================================================
    # Final rounding helpers
    # =========================================================
    def r0(x: float) -> int:
        try:
            return int(round(float(x)))
        except Exception:
            return 0

    # push useful breakdown totals (rounded for UI)
    out: Dict[str, Any] = {
        "ok": True,
        "totals": {
            "subtotal_before_overhead": r0(totals.subtotal_before_overhead),
            "additional_items_total": r0(totals.additional_items_total),
            "overhead_percent": float(overhead_p),
            "overhead_amount": r0(totals.overhead_amount),
            "galvanize_total": r0(totals.galvanize_total),
            "grand_total": r0(totals.grand_total),

            "total_weight_kg": round_f(totals.total_weight_kg, 3) or 0.0,

            "sum_materials": r0(totals.sum_materials),
            "sum_wages": r0(totals.sum_wages),
            "sum_sheet_material": r0(totals.sum_sheet_material),
            "sum_laser": r0(totals.sum_laser),
            "sum_labor": r0(totals.sum_labor),
            "sum_felt": r0(totals.sum_felt),
            "sum_plastic": r0(totals.sum_plastic),

            "sheet_weight_kg": round_f(totals.sheet_weight_kg, 3) or 0.0,
            "density_kg_m3": float(density),
        },
        "overhead": {
            "base": r0(base_for_overhead),
            "percent": float(overhead_p),
            "amount": r0(overhead_amount),
            "note": "galvanize_excluded",
        },
        "galvanize": galvanize_detail,
        "computed_lines": computed,
    }
    return out


def apply_supervisor_margins(
    *,
    base_total: float,
    extra_items: List[Dict[str, Any]],
    margin_dict: Dict[str, Any],
    weight_total: float,
    market_diff: float,
    dollar_rate: float,
) -> Dict[str, Any]:
    """
    Apply supervisor margins and compute obligation markup + invoice total.
    margin_dict keys:
      - "base_product"
      - "additional:<line_key>"
      - "__mode": "percent" | "coefficient" (optional, default backward compatible with coefficient)
    """
    def _num(x, d=0.0):
        try:
            v = float(x)
            return v if v == v else d
        except Exception:
            return d

    mode_raw = to_str((margin_dict or {}).get("__mode")).strip().lower()
    mode = mode_raw if mode_raw in {"percent", "coefficient"} else "coefficient"

    def _multiplier_from_raw(raw_value: Any, default: float) -> float:
        if mode == "percent":
            percent = max(0.0, _num(raw_value, 0.0))
            return 1.0 + (percent / 100.0)
        return max(0.0, _num(raw_value, default))

    base_margin = _multiplier_from_raw((margin_dict or {}).get("base_product", 1.0), 1.0)
    priced_base = max(0.0, _num(base_total, 0.0)) * base_margin

    extras_total = 0.0
    for it in (extra_items or []):
        lk = to_str(it.get("line_key") or it.get("line_id") or it.get("id"))
        key = f"additional:{lk}" if lk else None
        m = _multiplier_from_raw((margin_dict or {}).get(key, 1.0), 1.0) if key else 1.0
        extras_total += max(0.0, _num(it.get("base_total"), 0.0)) * m

    md = max(0.0, _num(market_diff, 0.0))
    dr = max(0.0001, _num(dollar_rate, 0.0))
    weight = max(0.0, _num(weight_total, 0.0))
    weight_obligation_markup = (weight * 0.83 * 1.1 * md) / dr if weight > 0 else 0.0

    invoice_total = priced_base + extras_total + weight_obligation_markup
    profit_total = (priced_base + extras_total) - (
        max(0.0, _num(base_total, 0.0)) +
        sum(max(0.0, _num(it.get("base_total"), 0.0)) for it in (extra_items or []))
    )

    return {
        "priced_base": priced_base,
        "priced_extras_total": extras_total,
        "weight_obligation": weight,
        "weight_obligation_markup": weight_obligation_markup,
        "invoice_total": invoice_total,
        "profit_total": profit_total,
    }
