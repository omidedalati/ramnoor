# core/custom_product_db_service.py
# -*- coding: utf-8 -*-
# DB-backed Custom Product (BOM) service (NO Flask/Blueprint/side effects)
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from core.db import db
from core.models import (
    CustomProduct,
    CustomProductLine,
    CustomProductAttachment,
    CustomProductSettings,
    CustomProductArchive,
)
from core.common import to_str, to_float
from core.admin_service import FILES, get_item_detail_for_api
from core.custom_product_state import (
    legacy_state_exists,
    load_legacy_state,
    parse_legacy_sheet_work_items,
    mark_legacy_state_migrated,
)

# =========================================================
# Config
# =========================================================

MAX_ATTACHMENTS_PER_PRODUCT = 10
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5MB
ALLOWED_IMAGE_MIME_PREFIX = "image/"

# fixed rows
FIXED_CODES = {
    "weld": "جوش",
    "polish": "پرداخت",
    "labor": "کارگری",
    "fasteners": "پیچ و مهره",
    "carton": "کارتن",
    "mark_label": "مارک و لیبل",
    "felt": "نمد",
    "plastic": "پلاستیک",
    "overhead": "سربار",
}

# line kinds
LK_ITEM = "item"                       # generic dataset item (qty * unit_price)
LK_MANUAL = "manual"                   # user-entered row (qty * unit_price)
LK_WAGE = "wage"                       # wage child row: parent_qty * unit_price (payload has parent key)
LK_PIPE = "pipe"                       # length_mm * weight_per_m * price_per_kg * qty
LK_PROFILE = "profile"                 # length_mm * weight_per_m * price_per_kg * qty
LK_PAINT = "paint"                     # weight_kg * price_per_kg * qty(optional)
LK_SHEET_WORK = "sheet_work"           # length_mm * width_mm * thickness_mm -> weight * price_per_kg + laser
LK_FIXED = "fixed"                     # fixed_code in payload_json (felt/plastic/labor/...)
LK_GALVANIZE = "galvanize"             # thickness_mm fixed + selection
LK_GALVANIZE_TRANSPORT = "galvanize_transport"  # direct cost (or default from settings)
LK_GROUP = "group"                     # optional UI grouping (not costed)

DEFAULT_DENSITY = 7900.0  # kg/m3

GALV_DEFAULT_THICKNESSES = (2, 3, 4)

ADDITIONAL_ITEM_KEY_RE = re.compile(r"^additional-[^-]+-(\d+)$")

# =========================================================
# Helpers
# =========================================================

def _nstr(v: Any) -> str:
    return to_str(v)

def _nfloat(v: Any, default: float = 0.0) -> float:
    x = to_float(v, None)
    return float(x) if x is not None else float(default)

def _nint(v: Any, default: int = 0) -> int:
    try:
        return int(float(_nfloat(v, default)))
    except Exception:
        return int(default)

def _clamp_nonneg(x: float) -> float:
    try:
        x2 = float(x)
    except Exception:
        return 0.0
    return x2 if x2 >= 0 else 0.0

def _clamp_percent(x: float) -> float:
    try:
        v = float(x)
    except Exception:
        return 0.0
    if v < 0:
        return 0.0
    if v > 100:
        return 100.0
    return v

def _round2(x: float) -> float:
    try:
        return round(float(x), 2)
    except Exception:
        return 0.0

def _round0(x: float) -> int:
    try:
        return int(round(float(x), 0))
    except Exception:
        return 0

def _safe_json(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (str, int, float, bool, list, dict)):
        return v
    return str(v)

def _extract_additional_archive_id(line: CustomProductLine) -> Optional[int]:
    payload = line.payload_json or {}
    if isinstance(payload, dict):
        for key in ("original_id", "archive_id", "source_id"):
            raw = payload.get(key)
            try:
                if raw is not None:
                    return int(raw)
            except Exception:
                pass

    m = ADDITIONAL_ITEM_KEY_RE.match(_nstr(line.line_key))
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None

def _get_user_id(user: Any) -> Optional[int]:
    if user is None:
        return None
    if isinstance(user, int):
        return int(user)
    try:
        uid = getattr(user, "id", None)
        return int(uid) if uid is not None else None
    except Exception:
        return None

def _ensure_owner(product: CustomProduct, user_id: Optional[int]) -> None:
    if product.created_by_user_id is not None and user_id is not None:
        if int(product.created_by_user_id) != int(user_id):
            raise PermissionError("not_owner")

def _norm_mm_key(v: Any) -> Optional[str]:
    x = to_float(v, None)
    if x is None:
        return None
    try:
        xf = float(x)
    except Exception:
        return None
    if xf <= 0:
        return None
    try:
        return str(int(float(xf)))
    except Exception:
        return None

def _clean_price_map(m: Any) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not isinstance(m, dict):
        return out
    for k, v in m.items():
        kk = _norm_mm_key(k)
        if not kk:
            continue
        pv = to_float(v, None)
        if pv is None:
            continue
        out[kk] = max(0.0, float(pv))
    return out

def _get_or_create_settings(user_id: Optional[int]) -> CustomProductSettings:
    if user_id is None:
        # transient defaults (not persisted)
        return CustomProductSettings(
            user_id=None,
            laser_lift_fee=0.0,
            laser_meter_fee_by_thickness_mm={},
            felt_price_per_kg=0.0,
            plastic_price_per_kg=0.0,
            labor_price_per_hour=0.0,
            galvanize_price_per_kg_by_thickness_mm={},
            transport_to_galvanize_default=0.0,
            steel_density_kg_m3=DEFAULT_DENSITY,
        )

    st = CustomProductSettings.query.filter_by(user_id=user_id).first()
    if st is not None:
        return st

    st = CustomProductSettings(user_id=user_id)
    db.session.add(st)
    db.session.commit()
    return st

def _get_or_create_product(
    product_code: str,
    *,
    group_slug: Optional[str],
    user_id: Optional[int],
    allow_non_owner: bool = False,
) -> CustomProduct:
    pc = _nstr(product_code) or "default"
    p = CustomProduct.query.filter_by(product_code=pc).first()
    if p is not None:
        if not allow_non_owner:
            _ensure_owner(p, user_id)
        return p

    p = CustomProduct(
        product_code=pc,
        group_slug=_nstr(group_slug) or None,
        created_by_user_id=user_id,
        name="",
        description="",
        include_galvanize=False,
        overhead_percent=0.0,
    )
    db.session.add(p)
    db.session.commit()
    return p

def _line_payload(line: CustomProductLine) -> Dict[str, Any]:
    return {
        "line_key": line.line_key,
        "line_kind": line.line_kind,
        "sort_order": line.sort_order,
        "title": line.title or "",
        "description": line.description or "",

        "dataset_key": line.dataset_key or "",
        "item_key": line.item_key or "",
        "item_name": line.item_name or "",

        "qty": float(line.qty or 0),
        "unit": line.unit or "",
        "unit_price": float(line.unit_price or 0),
        "weight_kg": (float(line.weight_kg) if line.weight_kg is not None else None),

        "length_mm": (float(line.length_mm) if line.length_mm is not None else None),
        "width_mm": (float(line.width_mm) if line.width_mm is not None else None),
        "thickness_mm": (float(line.thickness_mm) if line.thickness_mm is not None else None),

        "weight_per_m": (float(line.weight_per_m) if line.weight_per_m is not None else None),
        "price_per_kg": (float(line.price_per_kg) if line.price_per_kg is not None else None),

        "sheet_kind": line.sheet_kind or None,

        "laser_lifts": (float(line.laser_lifts) if line.laser_lifts is not None else None),
        "laser_meters": (float(line.laser_meters) if line.laser_meters is not None else None),

        "payload": (line.payload_json or {}),
    }

def _settings_payload(st: CustomProductSettings) -> Dict[str, Any]:
    return {
        "laser_lift_fee": float(st.laser_lift_fee or 0.0),
        "laser_meter_fee_by_thickness_mm": (st.laser_meter_fee_by_thickness_mm or {}),

        "felt_price_per_kg": float(st.felt_price_per_kg or 0.0),
        "plastic_price_per_kg": float(st.plastic_price_per_kg or 0.0),
        "labor_price_per_hour": float(st.labor_price_per_hour or 0.0),

        "galvanize_price_per_kg_by_thickness_mm": (st.galvanize_price_per_kg_by_thickness_mm or {}),
        "transport_to_galvanize_default": float(st.transport_to_galvanize_default or 0.0),

        "sheet_press_fee_per_hit": float(getattr(st, "sheet_press_fee_per_hit", 0.0) or 0.0),
        "sheet_bend_big_brake_fee_per_hit": float(getattr(st, "sheet_bend_big_brake_fee_per_hit", 0.0) or 0.0),
        "sheet_bend_big_manual_fee_per_hit": float(getattr(st, "sheet_bend_big_manual_fee_per_hit", 0.0) or 0.0),
        "sheet_bend_small_brake_fee_per_hit": float(getattr(st, "sheet_bend_small_brake_fee_per_hit", 0.0) or 0.0),
        "sheet_bend_small_manual_fee_per_hit": float(getattr(st, "sheet_bend_small_manual_fee_per_hit", 0.0) or 0.0),

        "steel_density_kg_m3": float(st.steel_density_kg_m3 or DEFAULT_DENSITY),
    }

def _meter_rate_for_thickness(st: CustomProductSettings, thickness_mm: float) -> float:
    """
    قاعده نهایی لیزر (برای پروژه نهایی):
    - اگر کلید ضخامت (int-string مثل "2") وجود داشت: همان را بگیر
    - اگر وجود نداشت ولی کلید "1" وجود داشت: به‌صورت خطی محاسبه کن:
        rate(th) = rate(1mm) * thickness_mm
      (این دقیقاً همان خواستهٔ «کاربر فقط ۱ میل را وارد کند» است.)
    """
    mp = st.laser_meter_fee_by_thickness_mm or {}
    th = _nfloat(thickness_mm, 0.0)
    if th <= 0:
        return 0.0

    # exact int key
    k_int = ""
    try:
        k_int = str(int(float(th)))
    except Exception:
        k_int = ""

    if k_int:
        try:
            v = float(mp.get(k_int, 0.0) or 0.0)
            if v > 0:
                return v
        except Exception:
            pass

    # fallback linear from 1mm
    try:
        base_1 = float(mp.get("1", 0.0) or 0.0)
    except Exception:
        base_1 = 0.0

    if base_1 <= 0:
        return 0.0

    return max(0.0, float(base_1) * float(th))

def _galv_rate_for_thickness(st: CustomProductSettings, thickness_mm: float) -> float:
    mp = st.galvanize_price_per_kg_by_thickness_mm or {}
    k = _norm_mm_key(thickness_mm)
    if not k:
        return 0.0
    try:
        return max(0.0, float(mp.get(k, 0.0) or 0.0))
    except Exception:
        return 0.0

def _ensure_default_galvanize_lines(product: CustomProduct, st: CustomProductSettings) -> bool:
    """
    اگر include_galvanize فعال باشد، خطوط پیش‌فرض ۲/۳/۴ + حمل را تضمین می‌کند.
    Side-effect: DB insert (idempotent).
    """
    if not bool(product.include_galvanize):
        return False

    existing: List[CustomProductLine] = (
        CustomProductLine.query
        .filter_by(product_id=product.id)
        .all()
    )

    have_th: Dict[int, bool] = {2: False, 3: False, 4: False}
    have_transport = False

    max_sort = 0
    for ln in existing:
        max_sort = max(max_sort, int(ln.sort_order or 0))
        if ln.line_kind == LK_GALVANIZE:
            th = _nint(ln.thickness_mm, 0)
            if th in have_th:
                have_th[th] = True
        if ln.line_kind == LK_GALVANIZE_TRANSPORT:
            have_transport = True

    created = False
    sort = max_sort + 10

    for th in GALV_DEFAULT_THICKNESSES:
        if have_th.get(th):
            continue
        created = True
        db.session.add(
            CustomProductLine(
                product_id=product.id,
                line_key=f"GALV_{th}",
                line_kind=LK_GALVANIZE,
                sort_order=sort,
                title=f"گالوانیزه {th} میل",
                description="",
                dataset_key=None,
                item_key=None,
                item_name="",
                qty=1.0,
                unit="",
                unit_price=0.0,
                weight_kg=None,
                length_mm=None,
                width_mm=None,
                thickness_mm=float(th),
                weight_per_m=None,
                price_per_kg=None,
                sheet_kind=None,
                laser_lifts=None,
                laser_meters=None,
                payload_json={"selected_line_keys": []},
            )
        )
        sort += 1

    if not have_transport:
        created = True
        db.session.add(
            CustomProductLine(
                product_id=product.id,
                line_key="GALV_TRANSPORT",
                line_kind=LK_GALVANIZE_TRANSPORT,
                sort_order=sort,
                title="حمل تا گالوانیزه",
                description="",
                dataset_key=None,
                item_key=None,
                item_name="",
                qty=1.0,
                unit="",
                unit_price=max(0.0, float(st.transport_to_galvanize_default or 0.0)),
                weight_kg=None,
                length_mm=None,
                width_mm=None,
                thickness_mm=None,
                weight_per_m=None,
                price_per_kg=None,
                sheet_kind=None,
                laser_lifts=None,
                laser_meters=None,
                payload_json={},
            )
        )

    if created:
        db.session.commit()

    return created

def _normalize_galvanize_selection_dict(
    lines: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Enforce exclusive selection across galvanize thickness lines.
    - Each selected line_key can belong to at most one galvanize line.
    - Invalid keys (missing/unknown) and disallowed kinds are removed.
    Non-galvanize lines are not changed.
    """
    if not isinstance(lines, list) or not lines:
        return lines

    key_to_kind: Dict[str, str] = {}
    for it in lines:
        if not isinstance(it, dict):
            continue
        lk = _nstr(it.get("line_key") or it.get("line_id") or it.get("id"))
        kind = _nstr(it.get("line_kind"))
        if lk and kind:
            key_to_kind[lk] = kind

    disallowed_kinds = {LK_GALVANIZE, LK_GALVANIZE_TRANSPORT, LK_GROUP}

    # process galvanize lines in incoming order (sort_order then list order)
    galv_indices: List[int] = []
    for i, it in enumerate(lines):
        if not isinstance(it, dict):
            continue
        if _nstr(it.get("line_kind")) == LK_GALVANIZE:
            galv_indices.append(i)

    # stable sort by sort_order (fallback to index)
    def _so(idx: int) -> int:
        try:
            return _nint(lines[idx].get("sort_order", idx), idx)
        except Exception:
            return idx

    galv_indices.sort(key=_so)

    seen: set = set()
    for i in galv_indices:
        it = lines[i]
        payload = it.get("payload") if isinstance(it.get("payload"), dict) else None
        if payload is None and isinstance(it.get("payload_json"), dict):
            payload = it.get("payload_json")
        if payload is None:
            payload = {}

        raw_keys = payload.get("selected_line_keys") or []
        if not isinstance(raw_keys, list):
            raw_keys = []

        cleaned: List[str] = []
        for k in raw_keys:
            kk = _nstr(k)
            if not kk:
                continue
            if kk in seen:
                continue
            kind = key_to_kind.get(kk)
            if not kind:
                continue
            if kind in disallowed_kinds:
                continue
            cleaned.append(kk)
            seen.add(kk)

        payload["selected_line_keys"] = cleaned

        # write back to the same field the input used (prefer "payload")
        if isinstance(it.get("payload"), dict):
            it["payload"] = payload
        else:
            it["payload_json"] = payload

    return lines

def _sync_primary_attachment(product: CustomProduct) -> None:
    """
    Ensure:
      - at most one attachment is_primary=True
      - product.primary_attachment_id points to that attachment (or is cleared)
    Side-effect: may commit changes if needed.
    """
    rows: List[CustomProductAttachment] = (
        CustomProductAttachment.query
        .filter_by(product_id=product.id)
        .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
        .all()
    )

    if not rows:
        changed = False
        if getattr(product, "primary_attachment_id", None) is not None:
            product.primary_attachment_id = None
            changed = True
        if changed:
            db.session.add(product)
            db.session.commit()
        return

    # find candidate by product.primary_attachment_id
    pid = getattr(product, "primary_attachment_id", None)
    primary_row: Optional[CustomProductAttachment] = None
    if pid is not None:
        for r in rows:
            if int(r.id) == int(pid):
                primary_row = r
                break

    # else: find existing is_primary=True
    if primary_row is None:
        for r in rows:
            try:
                if bool(getattr(r, "is_primary", False)):
                    primary_row = r
                    break
            except Exception:
                pass

    # else: default to first by sort_order
    if primary_row is None:
        primary_row = rows[0]

    desired_id = int(primary_row.id) if primary_row else None

    changed = False

    # normalize flags
    for r in rows:
        want = (desired_id is not None and int(r.id) == int(desired_id))
        cur = bool(getattr(r, "is_primary", False))
        if cur != want:
            try:
                r.is_primary = bool(want)
                db.session.add(r)
                changed = True
            except Exception:
                pass

    # normalize product pointer
    cur_pid = getattr(product, "primary_attachment_id", None)
    if desired_id is None:
        if cur_pid is not None:
            product.primary_attachment_id = None
            db.session.add(product)
            changed = True
    else:
        if cur_pid is None or int(cur_pid) != int(desired_id):
            product.primary_attachment_id = int(desired_id)
            db.session.add(product)
            changed = True

    if changed:
        db.session.commit()

# =========================================================
# Computation
# =========================================================

@dataclass
class ComputedLine:
    line_key: str
    line_kind: str
    title: str
    description: str
    qty: float
    unit_price: float
    total_cost: int
    weight_kg: float
    breakdown: Dict[str, Any]
    exclude_from_overhead_base: bool = False

def _compute_pipe_or_profile(ln: CustomProductLine, *, kind: str) -> ComputedLine:
    qty = _clamp_nonneg(_nfloat(ln.qty, 0.0))
    Lmm = _clamp_nonneg(_nfloat(ln.length_mm, 0.0))
    wpm = _clamp_nonneg(_nfloat(ln.weight_per_m, 0.0))
    ppk = _clamp_nonneg(_nfloat(ln.price_per_kg, 0.0))

    length_m = (Lmm / 1000.0) if Lmm > 0 else 0.0
    weight_kg = (length_m * wpm * qty) if (qty > 0 and length_m > 0 and wpm > 0) else 0.0
    material_cost = (weight_kg * ppk) if (weight_kg > 0 and ppk > 0) else 0.0

    title = ln.title or ln.item_name or (FILES.get(kind, {}).get("label", kind) if kind in FILES else kind)
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=ppk,  # price/kg (semantic)
        total_cost=_round0(material_cost),
        weight_kg=_round2(weight_kg),
        breakdown={
            "mode": "length_weight_price",
            "kind": kind,
            "qty": qty,
            "length_mm": Lmm,
            "length_m": _round2(length_m),
            "weight_per_m": wpm,
            "price_per_kg": ppk,
            "material_cost": _round0(material_cost),
        },
    )

def _compute_paint(ln: CustomProductLine) -> ComputedLine:
    qty = _clamp_nonneg(_nfloat(ln.qty, 1.0))
    weight_kg = _clamp_nonneg(_nfloat(ln.weight_kg, 0.0))
    ppk = _clamp_nonneg(_nfloat(ln.price_per_kg, 0.0))

    cost = (weight_kg * ppk * qty) if (qty > 0 and weight_kg > 0 and ppk > 0) else 0.0
    title = ln.title or ln.item_name or (FILES.get("paint", {}).get("label", "رنگ"))
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=ppk,
        total_cost=_round0(cost),
        weight_kg=_round2(weight_kg),
        breakdown={"mode": "weight_price", "qty": qty, "weight_kg": _round2(weight_kg), "price_per_kg": ppk},
    )

def _compute_sheet_work(ln: CustomProductLine, st: CustomProductSettings) -> ComputedLine:
    qty = _clamp_nonneg(_nfloat(ln.qty, 0.0))
    Lmm = _clamp_nonneg(_nfloat(ln.length_mm, 0.0))
    Wmm = _clamp_nonneg(_nfloat(ln.width_mm, 0.0))
    th = _clamp_nonneg(_nfloat(ln.thickness_mm, 0.0))

    density = _clamp_nonneg(_nfloat(st.steel_density_kg_m3, DEFAULT_DENSITY)) or DEFAULT_DENSITY

    Lm = (Lmm / 1000.0) if Lmm > 0 else 0.0
    Wm = (Wmm / 1000.0) if Wmm > 0 else 0.0
    Tm = (th / 1000.0) if th > 0 else 0.0
    vol_m3 = (Lm * Wm * Tm) if (Lm > 0 and Wm > 0 and Tm > 0) else 0.0

    weight_one = (vol_m3 * density) if vol_m3 > 0 else 0.0
    weight_total = (weight_one * qty) if (weight_one > 0 and qty > 0) else 0.0

    ppk = _clamp_nonneg(_nfloat(ln.price_per_kg, 0.0))
    sheet_cost = (weight_total * ppk) if (weight_total > 0 and ppk > 0) else 0.0

    lifts = _clamp_nonneg(_nfloat(ln.laser_lifts, 0.0))
    meters = _clamp_nonneg(_nfloat(ln.laser_meters, 0.0))

    lift_fee = _clamp_nonneg(_nfloat(st.laser_lift_fee, 0.0))
    meter_rate = _clamp_nonneg(_meter_rate_for_thickness(st, th))

    laser_lift_cost = (qty * lifts * lift_fee) if (qty > 0 and lifts > 0 and lift_fee > 0) else 0.0
    laser_meter_cost = (qty * meters * meter_rate) if (qty > 0 and meters > 0 and meter_rate > 0) else 0.0
    laser_cost = laser_lift_cost + laser_meter_cost

    # sheet ops stored in payload_json (press + bend, per-hit)
    payload = ln.payload_json if isinstance(ln.payload_json, dict) else {}
    ops = payload.get("sheet_ops") if isinstance(payload.get("sheet_ops"), dict) else {}

    press_hits = _clamp_nonneg(_nfloat(ops.get("press_hits"), 0.0))
    press_enabled = bool(ops.get("press_enabled")) or (press_hits > 0)
    press_rate = _clamp_nonneg(_nfloat(getattr(st, "sheet_press_fee_per_hit", 0.0), 0.0))
    press_cost = (qty * press_hits * press_rate) if (qty > 0 and press_enabled and press_hits > 0 and press_rate > 0) else 0.0

    bend_hits = _clamp_nonneg(_nfloat(ops.get("bend_hits"), 0.0))
    bend_enabled = bool(ops.get("bend_enabled")) or (bend_hits > 0)
    bend_size = _nstr(ops.get("bend_size")) if ops.get("bend_size") is not None else "small"
    bend_method = _nstr(ops.get("bend_method")) if ops.get("bend_method") is not None else "brake"
    if bend_size not in ("big", "small"):
        bend_size = "small"
    if bend_method not in ("manual", "brake"):
        bend_method = "brake"

    if bend_size == "big" and bend_method == "brake":
        bend_rate = _clamp_nonneg(_nfloat(getattr(st, "sheet_bend_big_brake_fee_per_hit", 0.0), 0.0))
    elif bend_size == "big" and bend_method == "manual":
        bend_rate = _clamp_nonneg(_nfloat(getattr(st, "sheet_bend_big_manual_fee_per_hit", 0.0), 0.0))
    elif bend_size == "small" and bend_method == "manual":
        bend_rate = _clamp_nonneg(_nfloat(getattr(st, "sheet_bend_small_manual_fee_per_hit", 0.0), 0.0))
    else:
        bend_rate = _clamp_nonneg(_nfloat(getattr(st, "sheet_bend_small_brake_fee_per_hit", 0.0), 0.0))

    bend_cost = (qty * bend_hits * bend_rate) if (qty > 0 and bend_enabled and bend_hits > 0 and bend_rate > 0) else 0.0
    ops_cost = press_cost + bend_cost

    total = sheet_cost + laser_cost + ops_cost

    title_base = ln.title or ln.item_name or "ورق"
    kind_label = _nstr(ln.sheet_kind) if ln.sheet_kind else ""
    title = f"{title_base} — {kind_label}" if kind_label else title_base

    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=ppk,
        total_cost=_round0(total),
        weight_kg=_round2(weight_total),
        breakdown={
            "mode": "sheet_weight_price_plus_laser",
            "density_kg_m3": density,
            "length_mm": Lmm,
            "width_mm": Wmm,
            "thickness_mm": th,
            "weight_one_kg": _round2(weight_one),
            "weight_total_kg": _round2(weight_total),
            "price_per_kg": ppk,
            "sheet_cost": _round0(sheet_cost),

            "laser_lifts": lifts,
            "laser_meters": meters,
            "laser_lift_fee": lift_fee,

            # IMPORTANT: rate may be linear from 1mm if map only has "1"
            "laser_meter_rate": meter_rate,
            "laser_lift_cost": _round0(laser_lift_cost),
            "laser_meter_cost": _round0(laser_meter_cost),
            "laser_cost": _round0(laser_cost),

            "sheet_ops": {
                "press_enabled": bool(press_enabled),
                "press_hits": _round2(press_hits),
                "press_rate": _round0(press_rate),
                "press_cost": _round0(press_cost),
                "bend_enabled": bool(bend_enabled),
                "bend_size": bend_size,
                "bend_method": bend_method,
                "bend_hits": _round2(bend_hits),
                "bend_rate": _round0(bend_rate),
                "bend_cost": _round0(bend_cost),
                "ops_cost": _round0(ops_cost),
            },
        },
    )

def _compute_simple_qty_price(ln: CustomProductLine) -> ComputedLine:
    qty = _clamp_nonneg(_nfloat(ln.qty, 0.0))
    unit_price = _clamp_nonneg(_nfloat(ln.unit_price, 0.0))
    total = qty * unit_price
    weight_kg = _clamp_nonneg(_nfloat(ln.weight_kg, 0.0))

    title = ln.title or ln.item_name or ln.line_kind
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=unit_price,
        total_cost=_round0(total),
        weight_kg=_round2(weight_kg),
        breakdown={"mode": "qty_price", "qty": qty, "unit_price": unit_price},
    )

def _extract_parent_key(payload: Dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        return ""
    for k in ("parent_line_key", "parent_id", "parent_line_id", "parentLineKey", "parentId"):
        v = payload.get(k)
        s = _nstr(v)
        if s:
            return s
    return ""

def _compute_wage(ln: CustomProductLine, *, parent_qty_map: Dict[str, float]) -> ComputedLine:
    payload = ln.payload_json or {}
    parent_key = _extract_parent_key(payload)
    parent_qty = _clamp_nonneg(_nfloat(parent_qty_map.get(parent_key, 0.0), 0.0)) if parent_key else 0.0

    # fallback: if parent unknown, use ln.qty directly (legacy)
    if parent_qty <= 0:
        parent_qty = _clamp_nonneg(_nfloat(ln.qty, 0.0))

    unit_wage = _clamp_nonneg(_nfloat(ln.unit_price, 0.0))
    total = parent_qty * unit_wage

    title = ln.title or _nstr(payload.get("label")) or "اجرت"
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=parent_qty,
        unit_price=unit_wage,
        total_cost=_round0(total),
        weight_kg=0.0,
        breakdown={
            "mode": "parent_qty_x_unit_wage",
            "parent_line_key": parent_key,
            "parent_qty": _round2(parent_qty),
            "unit_wage": unit_wage,
        },
    )

def _compute_fixed(ln: CustomProductLine, st: CustomProductSettings, *, context: Dict[str, Any]) -> ComputedLine:
    payload = ln.payload_json or {}
    code = _nstr(payload.get("fixed_code"))
    title = FIXED_CODES.get(code, ln.title or code or "ثابت")

    qty = _clamp_nonneg(_nfloat(ln.qty, 1.0))
    unit_price = _clamp_nonneg(_nfloat(ln.unit_price, 0.0))
    weight_kg = _clamp_nonneg(_nfloat(ln.weight_kg, 0.0))
    total = 0.0
    breakdown: Dict[str, Any] = {"fixed_code": code}

    if code in ("weld", "polish", "fasteners", "carton", "mark_label"):
        total = qty * unit_price
        breakdown.update({"mode": "direct", "qty": qty, "unit_price": unit_price})

    elif code == "labor":
        hours = qty
        rate = _clamp_nonneg(_nfloat(st.labor_price_per_hour, 0.0))
        total = hours * rate
        unit_price = rate
        breakdown.update({"mode": "hours_rate", "hours": hours, "rate": rate})

    elif code == "felt":
        kg = qty
        rate = _clamp_nonneg(_nfloat(st.felt_price_per_kg, 0.0))
        total = kg * rate
        unit_price = rate
        weight_kg = kg
        breakdown.update({"mode": "kg_rate", "kg": kg, "rate": rate})
        context["felt_kg"] = kg

    elif code == "plastic":
        felt_kg = _clamp_nonneg(_nfloat(context.get("felt_kg", 0.0), 0.0))
        plastic_kg = 0.8 * felt_kg
        rate = _clamp_nonneg(_nfloat(st.plastic_price_per_kg, 0.0))
        total = plastic_kg * rate
        qty = plastic_kg
        unit_price = rate
        weight_kg = plastic_kg
        breakdown.update({"mode": "derived_from_felt", "felt_kg": felt_kg, "plastic_kg": plastic_kg, "rate": rate})

    elif code == "overhead":
        breakdown.update({"mode": "product_level"})
        total = 0.0

    else:
        total = qty * unit_price
        breakdown.update({"mode": "direct_unknown_code", "qty": qty, "unit_price": unit_price})

    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=unit_price,
        total_cost=_round0(total),
        weight_kg=_round2(weight_kg),
        breakdown=breakdown,
    )

def _compute_galvanize(ln: CustomProductLine, st: CustomProductSettings, *, selected_weight_kg: float) -> ComputedLine:
    th = _clamp_nonneg(_nfloat(ln.thickness_mm, 0.0))
    rate = _clamp_nonneg(_galv_rate_for_thickness(st, th))
    weight_kg = _clamp_nonneg(_nfloat(selected_weight_kg, 0.0))
    total = weight_kg * rate

    title = ln.title or f"گالوانیزه {int(th) if th else ''} میل".strip()
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=1.0,
        unit_price=rate,
        total_cost=_round0(total),
        weight_kg=_round2(weight_kg),
        breakdown={
            "mode": "selected_weight_rate",
            "thickness_mm": th,
            "rate_per_kg": rate,
            "selected_weight_kg": _round2(weight_kg),
            "selected_line_keys": (ln.payload_json or {}).get("selected_line_keys", []),
        },
        exclude_from_overhead_base=True,
    )

def _compute_galvanize_transport(ln: CustomProductLine, st: CustomProductSettings) -> ComputedLine:
    qty = _clamp_nonneg(_nfloat(ln.qty, 1.0))
    up = _clamp_nonneg(_nfloat(ln.unit_price, 0.0))
    if up <= 0:
        up = _clamp_nonneg(_nfloat(st.transport_to_galvanize_default, 0.0))
    total = qty * up
    title = ln.title or "حمل تا گالوانیزه"
    return ComputedLine(
        line_key=ln.line_key,
        line_kind=ln.line_kind,
        title=title,
        description=ln.description or "",
        qty=qty,
        unit_price=up,
        total_cost=_round0(total),
        weight_kg=0.0,
        breakdown={"mode": "direct_or_default", "qty": qty, "unit_price": up},
        exclude_from_overhead_base=True,
    )

def compute_product(
    product: CustomProduct,
    *,
    user_id: Optional[int],
    include_lines: bool = True,
    allow_non_owner: bool = False,
) -> Dict[str, Any]:
    if not allow_non_owner:
        _ensure_owner(product, user_id)
    st = _get_or_create_settings(user_id)

    # ensure galvanize default lines if enabled
    _ensure_default_galvanize_lines(product, st)

    # keep primary attachment consistent (idempotent)
    try:
        _sync_primary_attachment(product)
    except Exception:
        pass

    # load lines ordered
    lines_db: List[CustomProductLine] = (
        CustomProductLine.query
        .filter_by(product_id=product.id)
        .order_by(CustomProductLine.sort_order.asc(), CustomProductLine.id.asc())
        .all()
    )

    # refresh additional-item price/weight/title from archive (no DB side-effects)
    additional_ids: List[int] = []
    for ln in lines_db:
        if ln.line_kind == "additional_item":
            aid = _extract_additional_archive_id(ln)
            if aid:
                additional_ids.append(aid)

    archive_by_id: Dict[int, CustomProductArchive] = {}
    if additional_ids:
        try:
            items = CustomProductArchive.query.filter(CustomProductArchive.id.in_(additional_ids)).all()
            archive_by_id = {int(it.id): it for it in items}
        except Exception:
            archive_by_id = {}

    if archive_by_id:
        changed = False
        for ln in lines_db:
            if ln.line_kind != "additional_item":
                continue
            aid = _extract_additional_archive_id(ln)
            if not aid:
                continue
            arch = archive_by_id.get(aid)
            if not arch:
                continue
            new_unit_price = float(arch.final_price or 0.0)
            new_weight_kg = float(arch.total_weight_kg or 0.0)
            if float(ln.unit_price or 0.0) != new_unit_price:
                ln.unit_price = new_unit_price
                changed = True
            if float(ln.weight_kg or 0.0) != new_weight_kg:
                ln.weight_kg = new_weight_kg
                changed = True
            if _nstr(ln.title) == "" and _nstr(arch.product_name or ""):
                ln.title = _nstr(arch.product_name or "")
                changed = True
            if _nstr(ln.description) == "" and _nstr(arch.product_desc or ""):
                ln.description = _nstr(arch.product_desc or "")
                changed = True
        if changed:
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

    # refresh dataset-backed generic item prices so admin dataset updates
    # are reflected in BOM even for non-property rows.
    item_sync_changed = False
    item_detail_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for ln in lines_db:
        if ln.line_kind != LK_ITEM:
            continue
        ds = _nstr(ln.dataset_key or "")
        ik = _nstr(ln.item_key or "")
        if not ds or not ik:
            continue

        cache_key = (ds, ik)
        detail = item_detail_cache.get(cache_key)
        if detail is None:
            try:
                detail = get_item_detail_for_api(ds, ik, include_raw=False)
            except Exception:
                detail = {"ok": False}
            if not isinstance(detail, dict):
                detail = {"ok": False}
            item_detail_cache[cache_key] = detail

        if not detail.get("ok"):
            continue

        ds_unit_price = to_float(detail.get("unit_price"), None)
        if ds_unit_price is not None:
            ds_unit_price = max(0.0, float(ds_unit_price))
            if float(ln.unit_price or 0.0) != ds_unit_price:
                ln.unit_price = ds_unit_price
                item_sync_changed = True

        ds_item_name = _nstr(detail.get("item_name") or "")
        if ds_item_name and _nstr(ln.item_name or "") != ds_item_name:
            ln.item_name = ds_item_name
            item_sync_changed = True

    if item_sync_changed:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()

    # parent qty map (raw qty)
    parent_qty_map: Dict[str, float] = {}
    for ln in lines_db:
        parent_qty_map[ln.line_key] = _clamp_nonneg(_nfloat(ln.qty, 0.0))

    # context pass: felt -> plastic
    context: Dict[str, Any] = {"felt_kg": 0.0}

    computed: List[ComputedLine] = []
    weights_by_linekey: Dict[str, float] = {}

    # first compute non-galvanize to know weights for selection
    for ln in lines_db:
        # skip galvanize lines here (computed later from selection)
        if ln.line_kind == LK_GALVANIZE:
            continue

        # overhead fixed line not computed here (product-level)
        if ln.line_kind == LK_FIXED and (_nstr((ln.payload_json or {}).get("fixed_code")) == "overhead"):
            continue

        if ln.line_kind == LK_PIPE:
            c = _compute_pipe_or_profile(ln, kind="pipe")
        elif ln.line_kind == LK_PROFILE:
            c = _compute_pipe_or_profile(ln, kind="profile")
        elif ln.line_kind == LK_PAINT:
            c = _compute_paint(ln)
        elif ln.line_kind == LK_SHEET_WORK:
            c = _compute_sheet_work(ln, st)
        elif ln.line_kind in (LK_ITEM, LK_MANUAL):
            c = _compute_simple_qty_price(ln)
        elif ln.line_kind == LK_WAGE:
            c = _compute_wage(ln, parent_qty_map=parent_qty_map)
        elif ln.line_kind == LK_GALVANIZE_TRANSPORT:
            c = _compute_galvanize_transport(ln, st)
        elif ln.line_kind == LK_FIXED:
            c = _compute_fixed(ln, st, context=context)
        elif ln.line_kind == LK_GROUP:
            c = ComputedLine(
                line_key=ln.line_key,
                line_kind=ln.line_kind,
                title=ln.title or ln.item_name or "گروه",
                description=ln.description or "",
                qty=_clamp_nonneg(_nfloat(ln.qty, 0.0)),
                unit_price=0.0,
                total_cost=0,
                weight_kg=0.0,
                breakdown={"mode": "group"},
            )
        else:
            c = _compute_simple_qty_price(ln)

        computed.append(c)
        weights_by_linekey[ln.line_key] = _clamp_nonneg(_nfloat(c.weight_kg, 0.0))

    # galvanize selection depends on other line weights (exclusive across thickness)
    disallowed_select_kinds = {LK_GALVANIZE, LK_GALVANIZE_TRANSPORT, LK_GROUP}
    kind_by_linekey: Dict[str, str] = {ln.line_key: ln.line_kind for ln in lines_db}

    used_keys: set = set()

    galv_lines_db = [ln for ln in lines_db if ln.line_kind == LK_GALVANIZE]
    for ln in galv_lines_db:
        payload = ln.payload_json or {}
        selected_keys = payload.get("selected_line_keys") or []
        if not isinstance(selected_keys, list):
            selected_keys = []

        sel_w = 0.0
        effective_keys: List[str] = []

        for k in selected_keys:
            kk = _nstr(k)
            if not kk:
                continue
            if kk in used_keys:
                continue
            k_kind = kind_by_linekey.get(kk)
            if not k_kind:
                continue
            if k_kind in disallowed_select_kinds:
                continue
            if kk not in weights_by_linekey:
                continue

            sel_w += _clamp_nonneg(_nfloat(weights_by_linekey.get(kk), 0.0))
            used_keys.add(kk)
            effective_keys.append(kk)

        # reflect sanitized keys in breakdown output (non-destructive to DB)
        if effective_keys != selected_keys:
            try:
                payload2 = dict(payload)
                payload2["selected_line_keys"] = effective_keys
                ln.payload_json = payload2
            except Exception:
                pass

        computed.append(_compute_galvanize(ln, st, selected_weight_kg=sel_w))

    # totals and overhead base
    subtotal_before_overhead = 0.0
    galvanize_total = 0.0
    additional_items_total = 0.0
    total_weight = 0.0

    for c in computed:
        total_weight += _clamp_nonneg(_nfloat(c.weight_kg, 0.0))
        if c.line_kind == "additional_item":
            additional_items_total += _clamp_nonneg(_nfloat(c.total_cost, 0.0))
        elif c.exclude_from_overhead_base:
            galvanize_total += _clamp_nonneg(_nfloat(c.total_cost, 0.0))
        else:
            if c.line_kind != LK_GROUP:
                subtotal_before_overhead += _clamp_nonneg(_nfloat(c.total_cost, 0.0))

    overhead_percent = _nfloat(product.overhead_percent, None)
    if overhead_percent is None:
        # Overhead is product-specific; no "default overhead percent" exists anymore.
        overhead_percent = 0.0
    overhead_percent = _clamp_percent(overhead_percent)

    overhead_amount = subtotal_before_overhead * (overhead_percent / 100.0) if overhead_percent > 0 else 0.0
    grand_total = subtotal_before_overhead + overhead_amount + galvanize_total + additional_items_total

    overhead_line = {
        "line_kind": "overhead_calc",
        "percent": overhead_percent,
        "base_cost": _round0(subtotal_before_overhead),
        "amount": _round0(overhead_amount),
        "note": "گالوانیزه و اقلام اضافی در پایه سربار لحاظ نمی‌شوند.",
    }

    out_lines: List[Dict[str, Any]] = []
    if include_lines:
        raw_map = {ln.line_key: _line_payload(ln) for ln in lines_db}
        for c in computed:
            raw = raw_map.get(c.line_key, {})
            out_lines.append({
                **raw,
                "computed": {
                    "total_cost": int(c.total_cost),
                    "weight_kg": float(c.weight_kg),
                    "breakdown": c.breakdown,
                    "exclude_from_overhead_base": bool(c.exclude_from_overhead_base),
                },
                "display": {"title": c.title, "description": c.description},
            })

    return {
        "ok": True,
        "product": {
            "product_code": product.product_code,
            "group_slug": product.group_slug,
            "name": product.name or "",
            "description": product.description or "",
            "include_galvanize": bool(product.include_galvanize),
            "overhead_percent": float(overhead_percent),
            "primary_attachment_id": (int(product.primary_attachment_id) if getattr(product, "primary_attachment_id", None) is not None else None),
        },
        "settings": _settings_payload(st),
        "lines": out_lines,
        "totals": {
            "total_weight_kg": _round2(total_weight),
            "subtotal_before_overhead": _round0(subtotal_before_overhead),
            "overhead_percent": float(overhead_percent),
            "overhead_amount": _round0(overhead_amount),
            "additional_items_total": _round0(additional_items_total),
            "galvanize_total": _round0(galvanize_total),
            "grand_total": _round0(grand_total),
        },
        "overhead": overhead_line,
    }

# =========================================================
# Public: Settings (compat layer)
# =========================================================

def get_settings(user: Any) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    st = _get_or_create_settings(user_id)
    return {"ok": True, "settings": _settings_payload(st)}

def update_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    if user_id is None:
        return {"ok": False, "error": "auth_required"}

    st = _get_or_create_settings(user_id)
    p = payload if isinstance(payload, dict) else {}

    # laser
    if "laser_lift_fee" in p:
        v = to_float(p.get("laser_lift_fee"), None)
        if v is not None:
            st.laser_lift_fee = max(0.0, float(v))

    if "laser_meter_fee_by_thickness_mm" in p:
        st.laser_meter_fee_by_thickness_mm = _clean_price_map(p.get("laser_meter_fee_by_thickness_mm"))

    # consumables / labor
    if "felt_price_per_kg" in p:
        v = to_float(p.get("felt_price_per_kg"), None)
        if v is not None:
            st.felt_price_per_kg = max(0.0, float(v))

    if "plastic_price_per_kg" in p:
        v = to_float(p.get("plastic_price_per_kg"), None)
        if v is not None:
            st.plastic_price_per_kg = max(0.0, float(v))

    if "labor_price_per_hour" in p:
        v = to_float(p.get("labor_price_per_hour"), None)
        if v is not None:
            st.labor_price_per_hour = max(0.0, float(v))

    # galvanize
    if "galvanize_price_per_kg_by_thickness_mm" in p:
        st.galvanize_price_per_kg_by_thickness_mm = _clean_price_map(p.get("galvanize_price_per_kg_by_thickness_mm"))

    if "transport_to_galvanize_default" in p:
        v = to_float(p.get("transport_to_galvanize_default"), None)
        if v is not None:
            st.transport_to_galvanize_default = max(0.0, float(v))

    # sheet ops
    for k in (
        "sheet_press_fee_per_hit",
        "sheet_bend_big_brake_fee_per_hit",
        "sheet_bend_big_manual_fee_per_hit",
        "sheet_bend_small_brake_fee_per_hit",
        "sheet_bend_small_manual_fee_per_hit",
    ):
        if k in p:
            v = to_float(p.get(k), None)
            if v is not None:
                setattr(st, k, max(0.0, float(v)))

    # density
    if "steel_density_kg_m3" in p:
        v = to_float(p.get("steel_density_kg_m3"), None)
        if v is not None and float(v) > 0:
            st.steel_density_kg_m3 = float(v)

    db.session.add(st)
    db.session.commit()
    return {"ok": True, "settings": _settings_payload(st)}

# =========================================================
# Public: Product CRUD
# =========================================================

def get_or_create_product(user: Any, product_code: str, *, group_slug: Optional[str] = None) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)
    return {"ok": True, "product": {"product_code": p.product_code, "group_slug": p.group_slug}}

def update_product_info(
    user: Any,
    product_code: str,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    include_galvanize: Optional[bool] = None,
    overhead_percent: Optional[float] = None,
    group_slug: Optional[str] = None,
    allow_non_owner: bool = False,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(
        product_code,
        group_slug=group_slug,
        user_id=user_id,
        allow_non_owner=allow_non_owner,
    )
    st = _get_or_create_settings(user_id)

    if name is not None:
        p.name = _nstr(name)
    if description is not None:
        p.description = _nstr(description)
    if include_galvanize is not None:
        p.include_galvanize = bool(include_galvanize)
    if overhead_percent is not None:
        op = to_float(overhead_percent, None)
        if op is not None:
            p.overhead_percent = _clamp_percent(float(op))
    if group_slug is not None:
        p.group_slug = _nstr(group_slug) or None

    db.session.add(p)
    db.session.commit()

    # ensure galvanize lines after enabling
    _ensure_default_galvanize_lines(p, st)

    return {"ok": True, "product": {"product_code": p.product_code}}

def get_product_payload(
    user: Any,
    product_code: str,
    *,
    group_slug: Optional[str] = None,
    include_lines: bool = True,
    allow_non_owner: bool = False,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(
        product_code,
        group_slug=group_slug,
        user_id=user_id,
        allow_non_owner=allow_non_owner,
    )
    return compute_product(p, user_id=user_id, include_lines=include_lines, allow_non_owner=allow_non_owner)

# Backward/compat name used in some modules
def get_product_lines(product_code: str, *, user_id: Optional[int] = None, group_slug: Optional[str] = None) -> Dict[str, Any]:
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)
    return compute_product(p, user_id=user_id, include_lines=True)

# =========================================================
# Public: Lines (replace-all)
# =========================================================

def replace_product_lines(
    user: Any,
    product_code: str,
    lines: List[Dict[str, Any]],
    *,
    group_slug: Optional[str] = None,
    allow_non_owner: bool = False,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(
        product_code,
        group_slug=group_slug,
        user_id=user_id,
        allow_non_owner=allow_non_owner,
    )

    if lines is None:
        lines = []
    if not isinstance(lines, list):
        return {"ok": False, "error": "invalid_lines"}

    # enforce exclusive galvanize selections (frontend safety-net)
    try:
        lines = _normalize_galvanize_selection_dict(lines)
    except Exception:
        pass

    # guard against duplicated line_key values from UI payloads
    # (e.g. duplicate GALVANIZE rows) to avoid UNIQUE constraint failures.
    deduped_rev: List[Dict[str, Any]] = []
    seen_line_keys = set()
    for it in reversed(lines):
        if not isinstance(it, dict):
            continue
        line_key = _nstr(it.get("line_key") or it.get("line_id") or it.get("id"))
        line_kind = _nstr(it.get("line_kind"))
        if not line_key or not line_kind:
            continue
        if line_key in seen_line_keys:
            continue
        seen_line_keys.add(line_key)
        deduped_rev.append(it)
    lines = list(reversed(deduped_rev))

    CustomProductLine.query.filter_by(product_id=p.id).delete(synchronize_session=False)
    db.session.commit()

    new_rows: List[CustomProductLine] = []
    for idx, it in enumerate(lines):
        if not isinstance(it, dict):
            continue

        line_key = _nstr(it.get("line_key") or it.get("line_id") or it.get("id"))
        line_kind = _nstr(it.get("line_kind"))
        if not line_key or not line_kind:
            continue

        payload_json = None
        if isinstance(it.get("payload"), dict):
            payload_json = it.get("payload")
        elif isinstance(it.get("payload_json"), dict):
            payload_json = it.get("payload_json")

        ln = CustomProductLine(
            product_id=p.id,
            line_key=line_key,
            line_kind=line_kind,
            sort_order=_nint(it.get("sort_order", idx), idx),

            title=_nstr(it.get("title") or ""),
            description=_nstr(it.get("description") or it.get("desc") or ""),

            dataset_key=_nstr(it.get("dataset_key") or "") or None,
            item_key=_nstr(it.get("item_key") or "") or None,
            item_name=_nstr(it.get("item_name") or ""),

            qty=_clamp_nonneg(_nfloat(it.get("qty", 1.0), 1.0)),
            unit=_nstr(it.get("unit") or ""),

            unit_price=_clamp_nonneg(_nfloat(it.get("unit_price", 0.0), 0.0)),
            weight_kg=(to_float(it.get("weight_kg"), None)),

            length_mm=(to_float(it.get("length_mm"), None)),
            width_mm=(to_float(it.get("width_mm"), None)),
            thickness_mm=(to_float(it.get("thickness_mm"), None)),

            weight_per_m=(to_float(it.get("weight_per_m"), None)),
            price_per_kg=(to_float(it.get("price_per_kg"), None)),

            sheet_kind=_nstr(it.get("sheet_kind") or "") or None,

            laser_lifts=(to_float(it.get("laser_lifts"), None)),
            laser_meters=(to_float(it.get("laser_meters"), None)),

            payload_json=payload_json,
        )
        new_rows.append(ln)

    if new_rows:
        db.session.bulk_save_objects(new_rows)
    db.session.commit()

    return get_product_payload(
        user,
        product_code,
        group_slug=group_slug,
        include_lines=True,
        allow_non_owner=allow_non_owner,
    )

# =========================================================
# Public: Attachments (images for product)
# =========================================================

def list_attachments(
    user: Any,
    product_code: str,
    *,
    group_slug: Optional[str] = None,
    include_data_b64: bool = False,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    try:
        _sync_primary_attachment(p)
    except Exception:
        pass

    rows: List[CustomProductAttachment] = (
        CustomProductAttachment.query
        .filter_by(product_id=p.id)
        .order_by(CustomProductAttachment.sort_order.asc(), CustomProductAttachment.id.asc())
        .all()
    )

    out: List[Dict[str, Any]] = []
    for r in rows:
        item = {
            "id": r.id,
            "filename": r.filename,
            "content_type": r.content_type,
            "sort_order": r.sort_order,
            "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None,
            "is_primary": bool(getattr(r, "is_primary", False)),
        }
        if include_data_b64:
            try:
                item["data_b64"] = base64.b64encode(r.data).decode("ascii")
            except Exception:
                item["data_b64"] = ""
        out.append(item)

    return {
        "ok": True,
        "attachments": out,
        "count": len(out),
        "max": MAX_ATTACHMENTS_PER_PRODUCT,
        "primary_attachment_id": (int(p.primary_attachment_id) if getattr(p, "primary_attachment_id", None) is not None else None),
    }

def add_attachments(
    user: Any,
    product_code: str,
    files: List[Tuple[str, str, bytes]],
    *,
    group_slug: Optional[str] = None,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    existing_count = CustomProductAttachment.query.filter_by(product_id=p.id).count()
    remaining = max(0, MAX_ATTACHMENTS_PER_PRODUCT - int(existing_count))

    if remaining <= 0:
        return {"ok": False, "error": "max_attachments_reached", "max": MAX_ATTACHMENTS_PER_PRODUCT}
    if not isinstance(files, list) or not files:
        return {"ok": False, "error": "no_files"}

    added = 0
    max_sort = (
        db.session.query(db.func.max(CustomProductAttachment.sort_order))
        .filter_by(product_id=p.id)
        .scalar()
    )
    base_sort = int(max_sort or 0)

    created_ids: List[int] = []

    for (filename, content_type, data) in files:
        if added >= remaining:
            break

        fn = _nstr(filename) or f"image_{added+1}.bin"
        ct = _nstr(content_type) or "application/octet-stream"
        blob = data if isinstance(data, (bytes, bytearray)) else b""

        if not blob:
            continue
        if len(blob) > MAX_ATTACHMENT_BYTES:
            continue
        if not ct.lower().startswith(ALLOWED_IMAGE_MIME_PREFIX):
            continue

        att = CustomProductAttachment(
            product_id=p.id,
            filename=fn,
            content_type=ct,
            data=bytes(blob),
            sort_order=base_sort + added + 1,
        )
        db.session.add(att)
        db.session.flush()  # get id without committing
        try:
            created_ids.append(int(att.id))
        except Exception:
            pass
        added += 1

    db.session.commit()

    # if no primary exists, set first added as primary
    try:
        _sync_primary_attachment(p)
    except Exception:
        pass

    return {"ok": True, "added": added, "max": MAX_ATTACHMENTS_PER_PRODUCT, "created_ids": created_ids}

def set_primary_attachment(
    user: Any,
    product_code: str,
    attachment_id: Optional[int],
    *,
    group_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sets the product's primary image:
      - marks selected attachment is_primary=True, others False
      - updates CustomProduct.primary_attachment_id
    """
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    if attachment_id is None:
        # clear primary
        rows: List[CustomProductAttachment] = (
            CustomProductAttachment.query
            .filter_by(product_id=p.id)
            .all()
        )
        for r in rows:
            try:
                if bool(getattr(r, "is_primary", False)):
                    r.is_primary = False
                    db.session.add(r)
            except Exception:
                pass
        try:
            p.primary_attachment_id = None
            db.session.add(p)
        except Exception:
            pass
        db.session.commit()
        return {"ok": True, "primary_attachment_id": None}

    att = CustomProductAttachment.query.filter_by(product_id=p.id, id=int(attachment_id)).first()
    if not att:
        return {"ok": False, "error": "not_found"}

    rows: List[CustomProductAttachment] = (
        CustomProductAttachment.query
        .filter_by(product_id=p.id)
        .all()
    )

    for r in rows:
        want = (int(r.id) == int(att.id))
        try:
            r.is_primary = bool(want)
            db.session.add(r)
        except Exception:
            pass

    try:
        p.primary_attachment_id = int(att.id)
        db.session.add(p)
    except Exception:
        pass

    db.session.commit()
    return {"ok": True, "primary_attachment_id": int(att.id)}

def delete_attachment(
    user: Any,
    product_code: str,
    attachment_id: int,
    *,
    group_slug: Optional[str] = None,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    att = CustomProductAttachment.query.filter_by(product_id=p.id, id=int(attachment_id)).first()
    if not att:
        return {"ok": False, "error": "not_found"}

    was_primary = False
    try:
        was_primary = bool(getattr(att, "is_primary", False)) or (
            getattr(p, "primary_attachment_id", None) is not None and int(p.primary_attachment_id) == int(att.id)
        )
    except Exception:
        was_primary = False

    db.session.delete(att)
    db.session.commit()

    if was_primary:
        try:
            _sync_primary_attachment(p)
        except Exception:
            pass

    return {"ok": True}

# =========================================================
# Optional: Dataset enrichment helpers (backend)
# =========================================================

def enrich_line_from_dataset(line: Dict[str, Any]) -> Dict[str, Any]:
    """
    با توجه به dataset_key/item_key، جزئیات مهم را از اکسل می‌گیرد
    و روی خط می‌نشیند (برای pipe/profile/paint/sheet_work).
    """
    if not isinstance(line, dict):
        return line

    ds = _nstr(line.get("dataset_key"))
    ik = _nstr(line.get("item_key"))
    if not ds or not ik:
        return line

    try:
        detail = get_item_detail_for_api(ds, ik, include_raw=True)
    except Exception:
        return line

    if not isinstance(detail, dict) or not detail.get("ok"):
        return line

    if not _nstr(line.get("item_name")):
        line["item_name"] = detail.get("item_name") or line.get("item_name") or ""

    if ds in ("pipe", "profile"):
        if line.get("weight_per_m") is None:
            line["weight_per_m"] = detail.get("weight_per_m")
        if line.get("price_per_kg") is None:
            line["price_per_kg"] = detail.get("price_per_kg") or detail.get("unit_price")

    if ds in ("paint", "sheet"):
        if line.get("price_per_kg") is None:
            line["price_per_kg"] = detail.get("price_per_kg") or detail.get("unit_price")

    return line

# =========================================================
# Legacy migration (compat)
# =========================================================

def migrate_legacy_state_if_needed(
    user: Any,
    product_code: str,
    *,
    group_slug: Optional[str] = None,
    mark_migrated: bool = True,
) -> Dict[str, Any]:
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    existing = CustomProductLine.query.filter_by(product_id=p.id).count()
    if existing and int(existing) > 0:
        return {"ok": True, "migrated": False, "reason": "already_has_lines"}

    if not legacy_state_exists(product_code):
        return {"ok": True, "migrated": False, "reason": "no_legacy_file"}

    legacy = load_legacy_state(product_code)
    items = parse_legacy_sheet_work_items(legacy)

    if not items:
        if mark_migrated:
            mark_legacy_state_migrated(product_code)
        return {"ok": True, "migrated": False, "reason": "legacy_empty_or_unrecognized"}

    rows: List[CustomProductLine] = []
    for i, it in enumerate(items):
        lk = _nstr(it.get("legacy_line_id") or f"LEGACY_{i+1}")
        payload = {
            "legacy": True,
            "legacy_kind": it.get("legacy_kind"),
            "outer_d_mm": it.get("outer_d_mm"),
            "inner_d_mm": it.get("inner_d_mm"),
            "lifts_hint": it.get("lifts"),
            "thickness_mm_hint": it.get("thickness_mm_hint"),
            "sheet_item_key_hint": it.get("sheet_item_key_hint"),
            "raw": it.get("raw"),
        }

        rows.append(
            CustomProductLine(
                product_id=p.id,
                line_key=lk,
                line_kind=LK_SHEET_WORK,
                sort_order=i,
                title="ورق‌کاری (Legacy)",
                description="",
                dataset_key="sheet",
                item_key=_nstr(it.get("sheet_item_key_hint") or "") or None,
                item_name="",
                qty=_clamp_nonneg(_nfloat(it.get("qty", 1.0), 1.0)),
                unit="",
                unit_price=0.0,
                weight_kg=None,
                length_mm=None,
                width_mm=None,
                thickness_mm=None,  # new system: user must enter
                weight_per_m=None,
                price_per_kg=None,
                sheet_kind="ring",
                laser_lifts=None,
                laser_meters=None,
                payload_json=payload,
            )
        )

    if rows:
        db.session.bulk_save_objects(rows)
        db.session.commit()

    if mark_migrated:
        mark_legacy_state_migrated(product_code)

    return {"ok": True, "migrated": True, "imported_lines": len(rows)}

def set_primary_attachment_by_index(
    user: Any,
    product_code: str,
    index: int,
    *,
    group_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Set the primary (main) image for a product by index (0-based).
    Only works if the attachment exists and belongs to the product.
    """
    user_id = _get_user_id(user)
    p = _get_or_create_product(product_code, group_slug=group_slug, user_id=user_id)

    if index < 0:
        # Clear primary attachment
        p.primary_attachment_id = None
        db.session.commit()
        return {"ok": True, "cleared": True}

    # Get all attachments sorted by sort_order
    attachments = (
        CustomProductAttachment.query
        .filter_by(product_id=p.id)
        .order_by(CustomProductAttachment.sort_order.asc())
        .all()
    )

    if index >= len(attachments):
        return {"ok": False, "error": "index_out_of_range", "max": len(attachments)}

    target = attachments[index]
    p.primary_attachment_id = target.id
    db.session.commit()

    return {"ok": True, "set": True, "attachment_id": target.id}
