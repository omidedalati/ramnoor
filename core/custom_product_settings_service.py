# core/custom_product_settings_service.py
# -*- coding: utf-8 -*-
# Custom Product Settings service (DB-backed) - NO Flask/Blueprint/side effects
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from core.db import db
from core.common import to_float
from core.models import CustomProductSettings


# =========================================================
# Helpers
# =========================================================

DEFAULT_DENSITY = 7900.0
GALV_FIXED_KEYS = ("2", "3", "4")   # fixed rows in UI
LASER_BASE_KEY = "1"               # user enters 1mm, backend may derive other thickness linearly


def _get_user_id(user: Any) -> Optional[int]:
    if user is None:
        return None
    if isinstance(user, int):
        try:
            return int(user)
        except Exception:
            return None
    try:
        uid = getattr(user, "id", None)
        return int(uid) if uid is not None else None
    except Exception:
        return None


def _norm_mm_key(v: Any) -> Optional[str]:
    """
    Thickness key used in *_by_thickness_mm maps.
    Accepts: 2, "2", 2.0, "2.0", "02" => "2"
    Returns None if invalid/non-positive.
    """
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


def _clamp_nonneg(v: Any, default: float = 0.0) -> float:
    x = to_float(v, None)
    if x is None:
        return float(default)
    try:
        xf = float(x)
    except Exception:
        return float(default)
    return xf if xf >= 0 else 0.0


def _clamp_percent(x: Any) -> float:
    v = to_float(x, None)
    if v is None:
        return 0.0
    try:
        f = float(v)
    except Exception:
        return 0.0
    if f < 0:
        return 0.0
    if f > 100:
        return 100.0
    return f


def _clean_price_map(m: Any) -> Dict[str, float]:
    """
    Normalize thickness->price map to:
      {"2": 123.0, "3": 456.0}
    Supports:
      - dict inputs
      - list of {thickness_mm|thickness|t, price|value|fee}
    Rules:
      - invalid thickness keys removed
      - price coerced to float and clamped >= 0
    """
    out: Dict[str, float] = {}

    if isinstance(m, dict):
        items = list(m.items())
    elif isinstance(m, list):
        items = []
        for it in m:
            if not isinstance(it, dict):
                continue
            th = it.get("thickness_mm", None)
            if th is None:
                th = it.get("thickness", None)
            if th is None:
                th = it.get("t", None)

            price = it.get("price", None)
            if price is None:
                price = it.get("value", None)
            if price is None:
                price = it.get("fee", None)

            items.append((th, price))
    else:
        return out

    for k, v in items:
        kk = _norm_mm_key(k)
        if not kk:
            continue
        out[kk] = _clamp_nonneg(v, 0.0)

    return out


def _ensure_keys(m: Dict[str, float], keys: Tuple[str, ...], default: float = 0.0) -> Dict[str, float]:
    if not isinstance(m, dict):
        m = {}
    out: Dict[str, float] = {}
    for k, v in m.items():
        kk = _norm_mm_key(k)
        if not kk:
            continue
        out[kk] = _clamp_nonneg(v, 0.0)
    for kk in keys:
        if kk not in out:
            out[kk] = float(default)
    return out


def _settings_payload(st: CustomProductSettings) -> Dict[str, Any]:
    return {
        "ok": True,
        "settings": {
            # Laser
            "laser_lift_fee": float(st.laser_lift_fee or 0.0),
            "laser_meter_fee_by_thickness_mm": (st.laser_meter_fee_by_thickness_mm or {}),

            # Felt / Plastic
            "felt_price_per_kg": float(st.felt_price_per_kg or 0.0),
            "plastic_price_per_kg": float(st.plastic_price_per_kg or 0.0),

            # Labor
            "labor_price_per_hour": float(st.labor_price_per_hour or 0.0),

            # Galvanize
            "galvanize_price_per_kg_by_thickness_mm": (st.galvanize_price_per_kg_by_thickness_mm or {}),
            "transport_to_galvanize_default": float(st.transport_to_galvanize_default or 0.0),

            # Sheet Ops (per hit)
            "sheet_press_fee_per_hit": float(getattr(st, "sheet_press_fee_per_hit", 0.0) or 0.0),
            "sheet_bend_big_brake_fee_per_hit": float(getattr(st, "sheet_bend_big_brake_fee_per_hit", 0.0) or 0.0),
            "sheet_bend_big_manual_fee_per_hit": float(getattr(st, "sheet_bend_big_manual_fee_per_hit", 0.0) or 0.0),
            "sheet_bend_small_brake_fee_per_hit": float(getattr(st, "sheet_bend_small_brake_fee_per_hit", 0.0) or 0.0),
            "sheet_bend_small_manual_fee_per_hit": float(getattr(st, "sheet_bend_small_manual_fee_per_hit", 0.0) or 0.0),

            # Constants
            "steel_density_kg_m3": float(st.steel_density_kg_m3 or DEFAULT_DENSITY),
        },
    }


def _commit() -> None:
    db.session.commit()


def _get_or_create(user_id: int) -> CustomProductSettings:
    st = CustomProductSettings.query.filter_by(user_id=user_id).first()
    if st is not None:
        return st
    st = CustomProductSettings(user_id=user_id)
    db.session.add(st)
    _commit()
    return st


def get_or_create_settings_for_user(user: Any) -> CustomProductSettings:
    user_id = _get_user_id(user)
    if user_id is None:
        raise PermissionError("auth_required")
    return _get_or_create(user_id)


# =========================================================
# Compatibility aliases (some modules expect these names)
# =========================================================

def get_user_settings(user: Any) -> Dict[str, Any]:
    return get_settings(user)


def set_user_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    return update_settings(user, payload)


# =========================================================
# Public: get
# =========================================================

def get_settings(user: Any) -> Dict[str, Any]:
    st = get_or_create_settings_for_user(user)

    # enforce minimal expected keys for UI stability
    st.laser_meter_fee_by_thickness_mm = _ensure_keys(
        st.laser_meter_fee_by_thickness_mm or {},
        (LASER_BASE_KEY,),
        default=0.0,
    )
    st.galvanize_price_per_kg_by_thickness_mm = _ensure_keys(
        st.galvanize_price_per_kg_by_thickness_mm or {},
        GALV_FIXED_KEYS,
        default=0.0,
    )

    db.session.add(st)
    _commit()
    return _settings_payload(st)


# =========================================================
# Update helpers (accept canonical + legacy + final-UI keys)
# =========================================================

def _extract_laser_payload(payload: Dict[str, Any]) -> Tuple[Optional[float], Optional[Dict[str, float]]]:
    """
    Canonical:
      laser_lift_fee
      laser_meter_fee_by_thickness_mm

    Final UI (no add-row):
      laser_meter_fee_1mm
      laser_meter_fee_per_mm
      laser_meter_fee_base_1mm

    Legacy:
      cost_per_lift
      per_m_by_thickness
      meter_fee_by_thickness
    """
    lift: Optional[float] = None
    if "laser_lift_fee" in payload:
        lift = to_float(payload.get("laser_lift_fee"), None)
    elif "cost_per_lift" in payload:
        lift = to_float(payload.get("cost_per_lift"), None)

    mp: Optional[Dict[str, float]] = None

    # canonical map
    if "laser_meter_fee_by_thickness_mm" in payload:
        mp = _clean_price_map(payload.get("laser_meter_fee_by_thickness_mm"))

    # legacy maps
    elif "per_m_by_thickness" in payload:
        mp = _clean_price_map(payload.get("per_m_by_thickness"))
    elif "meter_fee_by_thickness" in payload:
        mp = _clean_price_map(payload.get("meter_fee_by_thickness"))

    # final UI single base key
    else:
        for k in ("laser_meter_fee_1mm", "laser_meter_fee_per_mm", "laser_meter_fee_base_1mm"):
            if k in payload:
                v = to_float(payload.get(k), None)
                if v is not None:
                    mp = {LASER_BASE_KEY: _clamp_nonneg(v, 0.0)}
                break

    if mp is not None:
        # ensure base key exists (needed for linear derive in backend compute)
        mp = _ensure_keys(mp, (LASER_BASE_KEY,), default=0.0)

    if lift is not None:
        lift = max(0.0, float(lift))

    return lift, mp


def _extract_galvanize_payload(payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, float]], Optional[float]]:
    """
    Canonical:
      galvanize_price_per_kg_by_thickness_mm (map)
      transport_to_galvanize_default

    Final UI fixed rows (optional alternative):
      galvanize_2mm, galvanize_3mm, galvanize_4mm
    """
    mp: Optional[Dict[str, float]] = None

    if "galvanize_price_per_kg_by_thickness_mm" in payload:
        mp = _clean_price_map(payload.get("galvanize_price_per_kg_by_thickness_mm"))

    else:
        # fixed fields
        found_any = False
        tmp: Dict[str, float] = {}
        for key, outk in (("galvanize_2mm", "2"), ("galvanize_3mm", "3"), ("galvanize_4mm", "4")):
            if key in payload:
                found_any = True
                tmp[outk] = _clamp_nonneg(payload.get(key), 0.0)
        if found_any:
            mp = tmp

    if mp is not None:
        mp = _ensure_keys(mp, GALV_FIXED_KEYS, default=0.0)

    tr: Optional[float] = None
    if "transport_to_galvanize_default" in payload:
        tr = to_float(payload.get("transport_to_galvanize_default"), None)
        if tr is not None:
            tr = max(0.0, float(tr))

    return mp, tr


# =========================================================
# Public API: full update
# =========================================================

def update_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Full update (all sections). All fields optional.

    Canonical keys:
      - laser_lift_fee
      - laser_meter_fee_by_thickness_mm
      - felt_price_per_kg
      - plastic_price_per_kg
      - labor_price_per_hour
      - galvanize_price_per_kg_by_thickness_mm
      - transport_to_galvanize_default
      - steel_density_kg_m3

    Final UI keys:
      - laser_meter_fee_1mm (or laser_meter_fee_per_mm)
      - galvanize_2mm, galvanize_3mm, galvanize_4mm
    """
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)

    # ---------------- Laser
    lift, mp = _extract_laser_payload(payload)
    if lift is not None:
        st.laser_lift_fee = float(lift)
    if mp is not None:
        st.laser_meter_fee_by_thickness_mm = mp

    # ---------------- Felt / Plastic
    if "felt_price_per_kg" in payload:
        st.felt_price_per_kg = _clamp_nonneg(payload.get("felt_price_per_kg"), 0.0)

    if "plastic_price_per_kg" in payload:
        st.plastic_price_per_kg = _clamp_nonneg(payload.get("plastic_price_per_kg"), 0.0)

    # ---------------- Labor
    if "labor_price_per_hour" in payload:
        st.labor_price_per_hour = _clamp_nonneg(payload.get("labor_price_per_hour"), 0.0)

    # ---------------- Galvanize
    g_mp, g_tr = _extract_galvanize_payload(payload)
    if g_mp is not None:
        st.galvanize_price_per_kg_by_thickness_mm = g_mp
    if g_tr is not None:
        st.transport_to_galvanize_default = float(g_tr)

    # ---------------- Sheet Ops (per hit)
    if "sheet_press_fee_per_hit" in payload:
        st.sheet_press_fee_per_hit = _clamp_nonneg(payload.get("sheet_press_fee_per_hit"), 0.0)
    if "sheet_bend_big_brake_fee_per_hit" in payload:
        st.sheet_bend_big_brake_fee_per_hit = _clamp_nonneg(payload.get("sheet_bend_big_brake_fee_per_hit"), 0.0)
    if "sheet_bend_big_manual_fee_per_hit" in payload:
        st.sheet_bend_big_manual_fee_per_hit = _clamp_nonneg(payload.get("sheet_bend_big_manual_fee_per_hit"), 0.0)
    if "sheet_bend_small_brake_fee_per_hit" in payload:
        st.sheet_bend_small_brake_fee_per_hit = _clamp_nonneg(payload.get("sheet_bend_small_brake_fee_per_hit"), 0.0)
    if "sheet_bend_small_manual_fee_per_hit" in payload:
        st.sheet_bend_small_manual_fee_per_hit = _clamp_nonneg(payload.get("sheet_bend_small_manual_fee_per_hit"), 0.0)

    # ---------------- Constants
    if "steel_density_kg_m3" in payload:
        v = to_float(payload.get("steel_density_kg_m3"), None)
        if v is not None and float(v) > 0:
            st.steel_density_kg_m3 = float(v)

    # enforce fixed keys for UI stability
    st.laser_meter_fee_by_thickness_mm = _ensure_keys(
        st.laser_meter_fee_by_thickness_mm or {},
        (LASER_BASE_KEY,),
        default=0.0,
    )
    st.galvanize_price_per_kg_by_thickness_mm = _ensure_keys(
        st.galvanize_price_per_kg_by_thickness_mm or {},
        GALV_FIXED_KEYS,
        default=0.0,
    )
    if not st.steel_density_kg_m3 or float(st.steel_density_kg_m3) <= 0:
        st.steel_density_kg_m3 = DEFAULT_DENSITY

    db.session.add(st)
    _commit()
    return _settings_payload(st)


# =========================================================
# Public API: section updates
# =========================================================

def set_laser_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)
    lift, mp = _extract_laser_payload(payload)

    if lift is not None:
        st.laser_lift_fee = float(lift)
    if mp is not None:
        st.laser_meter_fee_by_thickness_mm = mp

    st.laser_meter_fee_by_thickness_mm = _ensure_keys(
        st.laser_meter_fee_by_thickness_mm or {},
        (LASER_BASE_KEY,),
        default=0.0,
    )

    db.session.add(st)
    _commit()
    return _settings_payload(st)


def set_consumables_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)

    if "felt_price_per_kg" in payload:
        st.felt_price_per_kg = _clamp_nonneg(payload.get("felt_price_per_kg"), 0.0)
    if "plastic_price_per_kg" in payload:
        st.plastic_price_per_kg = _clamp_nonneg(payload.get("plastic_price_per_kg"), 0.0)

    db.session.add(st)
    _commit()
    return _settings_payload(st)


def set_labor_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)
    if "labor_price_per_hour" in payload:
        st.labor_price_per_hour = _clamp_nonneg(payload.get("labor_price_per_hour"), 0.0)

    db.session.add(st)
    _commit()
    return _settings_payload(st)


def set_galvanize_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)

    g_mp, g_tr = _extract_galvanize_payload(payload)
    if g_mp is not None:
        st.galvanize_price_per_kg_by_thickness_mm = g_mp
    if g_tr is not None:
        st.transport_to_galvanize_default = float(g_tr)

    st.galvanize_price_per_kg_by_thickness_mm = _ensure_keys(
        st.galvanize_price_per_kg_by_thickness_mm or {},
        GALV_FIXED_KEYS,
        default=0.0,
    )

    db.session.add(st)
    _commit()
    return _settings_payload(st)


def set_overhead_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)
    # Deprecated: overhead default is no longer a user setting.

    db.session.add(st)
    _commit()
    return _settings_payload(st)


def set_constants_settings(user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    st = get_or_create_settings_for_user(user)

    if "steel_density_kg_m3" in payload:
        v = to_float(payload.get("steel_density_kg_m3"), None)
        if v is not None and float(v) > 0:
            st.steel_density_kg_m3 = float(v)

    if not st.steel_density_kg_m3 or float(st.steel_density_kg_m3) <= 0:
        st.steel_density_kg_m3 = DEFAULT_DENSITY

    db.session.add(st)
    _commit()
    return _settings_payload(st)
