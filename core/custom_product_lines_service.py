# core/custom_product_lines_service.py
# -*- coding: utf-8 -*-
# فقط فانکشن‌ها — بدون Flask/Blueprint/side effects
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.admin_service import FILES, load_table
from core.common import is_blank, to_str, to_float
from core.keys import norm_item_key, keys_equivalent
from core.pipe import pipe_extract_spec_from_row
from core.ring import ring_build_main_line, ring_chain_laser_for_sequence
from core.item_detail import build_item_detail_payload
from core.custom_product_state import _load_state, _save_state

from core.dataset_resolver import (
    sheet_dataset_key as _sheet_dataset_key,
    laser_dataset_key as _laser_dataset_key,
    _load_sheet_item as _load_sheet_item,
    _load_laser_rows as _load_laser_rows,
    _extract_sheet_thickness_mm as _extract_sheet_thickness_mm,
    _extract_sheet_price_per_kg as _extract_sheet_price_per_kg,
)

from core.plate_bracket import (
    build_plate_bracket_lines as _build_plate_bracket_lines_from_state,
    upsert_plate_bracket_item_into_state as _upsert_plate_item_state,
)

# ✅ پیش‌فرض ورق رینگ‌ها (کاربر می‌تواند با set_ring_sheet_for_product تغییر دهد)
DEFAULT_RING_SHEET_NAME = "ورق - سیاه ضخامت 6 میل سایز 6*1.25"


# =========================================================
# Internal helpers
# =========================================================

def _first_non_blank(*vals: Any, default: str = "") -> str:
    for v in vals:
        s = to_str(v)
        if s:
            return s
    return default


def _meta_col(meta: Dict[str, Any], key: str, default: str) -> str:
    v = meta.get(key)
    if not is_blank(v):
        return str(v).strip()
    return default


def _meta_price_col(meta: Dict[str, Any], *, fallbacks: Optional[List[str]] = None) -> Optional[str]:
    cols = meta.get("price_cols") or []
    if isinstance(cols, (list, tuple)) and cols and not is_blank(cols[0]):
        return str(cols[0]).strip()
    for c in (fallbacks or []):
        if not is_blank(c):
            return str(c).strip()
    return None


def _row_search_blob(dataset_key: str, row: Dict[str, Any], meta: Dict[str, Any]) -> str:
    key_col = _meta_col(meta, "key_col", "كد كالا")
    name_col = _meta_col(meta, "name_col", "نام کالا")

    parts = [
        dataset_key,
        to_str(row.get(key_col)),
        to_str(row.get(name_col)),
        to_str(row.get("شرح")),
        to_str(row.get("نام")),
        to_str(row.get("کد")),
        to_str(row.get("code")),
        to_str(row.get("name")),
        to_str(row.get("desc")),
    ]
    return " ".join([p for p in parts if p]).lower()


def _safe_limit(limit: Any, default: int = 200, max_cap: int = 5000) -> int:
    n = to_float(limit, None)
    if n is None:
        return default
    try:
        n2 = int(n)
    except Exception:
        return default
    if n2 <= 0:
        return default
    return min(n2, max_cap)


def _normalize_ws(s: Any) -> str:
    return " ".join(to_str(s).split())


def _sum_cost(lines: List[Dict[str, Any]], field: str) -> float:
    total = 0.0
    for ln in (lines or []):
        total += float(to_float(ln.get(field), 0.0) or 0.0)
    return total


def _sum_weight(lines: List[Dict[str, Any]], field: str = "weight_kg") -> float:
    total = 0.0
    for ln in (lines or []):
        total += float(to_float(ln.get(field), 0.0) or 0.0)
    return total


# =========================================================
# Backward-compatible wrappers
# =========================================================

def _resolve_sheet_dataset_key() -> Optional[str]:
    return _sheet_dataset_key()


def _resolve_laser_dataset_key() -> Optional[str]:
    return _laser_dataset_key()


def _resolve_pipe_dataset_key() -> Optional[str]:
    for k in ("pipe", "pipes", "لوله"):
        if k in FILES:
            return k
    return None


# =========================================================
# Find row by key (numeric-equivalent safe)
# =========================================================

def find_row_by_item_key(
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
    item_key: str,
) -> Optional[Dict[str, Any]]:
    if not rows:
        return None

    key_col = _meta_col(meta, "key_col", "كد كالا")
    target = to_str(item_key)
    if not target:
        return None

    for r in rows:
        if keys_equivalent(r.get(key_col), target):
            return r
    return None


# =========================================================
# ✅ Find row by NAME (exact, then contains)
# =========================================================

def find_row_by_item_name(
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
    wanted_name: str,
) -> Optional[Dict[str, Any]]:
    """
    انتخاب ردیف بر اساس ستون name_col:
      1) match دقیق (با normalize whitespace)
      2) fallback: contains
    """
    if not rows:
        return None

    name_col = _meta_col(meta, "name_col", "نام کالا")
    wanted = _normalize_ws(wanted_name)
    if not wanted:
        return None

    for r in rows:
        if _normalize_ws(r.get(name_col)) == wanted:
            return r

    for r in rows:
        v = _normalize_ws(r.get(name_col))
        if wanted in v:
            return r

    return None


# =========================================================
# ✅ Default ring sheet auto-select (by NAME)
# =========================================================

def _auto_set_default_ring_sheet_if_missing(
    product_id: str,
    state: Dict[str, Any],
    *,
    default_sheet_name: str = DEFAULT_RING_SHEET_NAME,
) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    اگر ring_sheet_item_key ست نشده باشد:
      - دیتاست ورق را لود می‌کند
      - آیتم را با name_col و DEFAULT_RING_SHEET_NAME پیدا می‌کند
      - ring_sheet_item_key را در state ست می‌کند (key_col)
    خروجی:
      (sheet_item_key, error, sheet_item_payload)
    """
    cur = to_str((state or {}).get("ring_sheet_item_key"))
    if cur:
        return norm_item_key(cur), None, None

    ds = _resolve_sheet_dataset_key() or "sheet"
    df, meta = load_table(ds)
    if df is None or df.empty:
        return None, "empty_sheet_dataset", None

    rows = df.to_dict(orient="records")
    row = find_row_by_item_name(rows, meta, default_sheet_name)
    if not row:
        return None, "default_ring_sheet_not_found", None

    key_col = _meta_col(meta, "key_col", "كد كالا")
    sik = norm_item_key(row.get(key_col))
    if not sik:
        return None, "default_ring_sheet_missing_key", None

    state["ring_sheet_item_key"] = sik
    _save_state(product_id, state)

    payload = build_item_detail_payload(ds, row, meta)
    return sik, None, payload


def _ensure_ring_sheet_item_key(product_id: str, state: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    sik = to_str((state or {}).get("ring_sheet_item_key"))
    if sik:
        return norm_item_key(sik), None

    sik2, err, _payload = _auto_set_default_ring_sheet_if_missing(product_id, state)
    if err:
        return None, err
    return sik2, None


# =========================================================
# Pipe dataset helpers
# =========================================================

def _load_pipe_rows() -> Tuple[List[Dict[str, Any]], Dict[str, Any], Optional[str]]:
    ds = _resolve_pipe_dataset_key()
    if not ds:
        return [], {}, "missing_pipe_dataset"

    df, meta = load_table(ds)
    if df is None or df.empty:
        return [], (meta or {}), "empty_pipe_dataset"

    rows = df.to_dict(orient="records")
    if not isinstance(meta, dict):
        meta = {}
    return rows, meta, None


def _ensure_pipe_outer_d_mm_by_name(pipes: List[Dict[str, Any]]) -> Tuple[bool, List[str], Optional[str]]:
    """
    اگر pipe.outer_d_mm خالی باشد، با item_name می‌رود دیتاست pipe و OD را در می‌آورد.
    خروجی:
      ok: آیا همه‌ی pipeهای نیازمند lookup با موفقیت پر شدند؟
      missing_names: لیست نام‌هایی که پیدا نشدند
      error: اگر دیتاست pipe مشکل داشت
    """
    need: List[Dict[str, Any]] = []
    for p in (pipes or []):
        if not isinstance(p, dict):
            continue
        od = to_float(p.get("outer_d_mm"), None)
        nm = to_str(p.get("item_name"))
        if (od is None or od <= 0) and nm:
            need.append(p)

    if not need:
        return True, [], None

    pipe_rows, pipe_meta, err = _load_pipe_rows()
    if err:
        return False, [to_str(p.get("item_name")) for p in need], err

    missing: List[str] = []
    for p in need:
        nm = to_str(p.get("item_name"))
        row = find_row_by_item_name(pipe_rows, pipe_meta, nm)
        if not row:
            missing.append(nm)
            continue

        spec = pipe_extract_spec_from_row(row, pipe_meta)
        od2 = to_float(spec.get("outer_d_mm"), None)
        if od2 is None or od2 <= 0:
            missing.append(nm)
            continue

        p["outer_d_mm"] = float(od2)

        # optional debug/UI fill
        if not to_str(p.get("item_key")) and to_str(spec.get("item_key")):
            p["item_key"] = to_str(spec.get("item_key"))
        if not to_str(p.get("size_text")) and to_str(spec.get("size_text")):
            p["size_text"] = to_str(spec.get("size_text"))
        if not to_str(p.get("hover_text")) and to_str(spec.get("hover_text")):
            p["hover_text"] = to_str(spec.get("hover_text"))

    return (len(missing) == 0), missing, None


# =========================================================
# Generic catalog search (local)
# =========================================================

def search_catalog(
    dataset_key: str,
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
    query: str = "",
    *,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    if not rows:
        return []

    dk = to_str(dataset_key)
    dataset_label = _first_non_blank(meta.get("label"), meta.get("dataset_label"), dk, default=dk)

    key_col = _meta_col(meta, "key_col", "كد كالا")
    name_col = _meta_col(meta, "name_col", "نام کالا")
    pcol = _meta_price_col(meta, fallbacks=["فی", "قیمت", "unit_price", "price", "value"])

    q = (query or "").strip().lower()
    lim = _safe_limit(limit)

    out: List[Dict[str, Any]] = []
    for r in rows:
        if q and (q not in _row_search_blob(dk, r, meta)):
            continue

        item_key = to_str(r.get(key_col))
        item_name = to_str(r.get(name_col))
        if not item_key and not item_name:
            continue

        unit_price = to_float(r.get(pcol), None) if pcol else None

        out.append({
            "dataset_key": dk,
            "dataset_label": dataset_label,
            "item_key": item_key,
            "item_name": item_name,
            "unit_price": unit_price,
        })

        if len(out) >= lim:
            break

    return out


# =========================================================
# Pipe catalog search (special)
# =========================================================

def search_pipe_catalog(
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
    query: str = "",
    *,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    if not rows:
        return []

    dataset_label = _first_non_blank(meta.get("label"), meta.get("dataset_label"), "لوله", default="لوله")
    pcol = _meta_price_col(meta, fallbacks=["قیمت_کیلو", "price_per_kg", "unit_price", "قیمت", "قیمت_کیلو"])

    q = (query or "").strip().lower()
    lim = _safe_limit(limit)

    out: List[Dict[str, Any]] = []
    for r in rows:
        if q and (q not in _row_search_blob("pipe", r, meta)):
            continue

        spec = pipe_extract_spec_from_row(r, meta)

        unit_price = to_float(r.get(pcol), None) if pcol else None
        if unit_price is None:
            unit_price = to_float(spec.get("price_per_kg"), None)

        out.append({
            "dataset_key": "pipe",
            "dataset_label": dataset_label,
            "item_key": to_str(spec.get("item_key")),
            "item_name": to_str(spec.get("item_name")),
            "unit_price": unit_price,
            "size_text": to_str(spec.get("size_text")),
            "hover_text": to_str(spec.get("hover_text")),
        })

        if len(out) >= lim:
            break

    return out


# =========================================================
# Sheet catalog search
# =========================================================

def search_sheet_catalog(query: str = "", *, limit: int = 200) -> Dict[str, Any]:
    ds = _resolve_sheet_dataset_key() or "sheet"

    df, meta = load_table(ds)
    rows = [] if df is None else df.to_dict(orient="records")
    out = search_catalog(ds, rows, meta, query, limit=limit)

    return {
        "ok": True,
        "dataset_key": ds,
        "dataset_label": _first_non_blank(meta.get("label"), meta.get("dataset_label"), "ورق", default="ورق"),
        "items": out,
        "count": len(out),
    }


# =========================================================
# Item detail payload (برای Popup)
# =========================================================

def get_item_detail(
    dataset_key: str,
    rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
    item_key: str,
) -> Dict[str, Any]:
    r = find_row_by_item_key(rows, meta, item_key)
    if not r:
        return {"ok": False, "error": "item_not_found", "dataset_key": to_str(dataset_key), "item_key": to_str(item_key)}
    return build_item_detail_payload(to_str(dataset_key), r, meta)


# =========================================================
# Ring: state APIs
# =========================================================

def set_ring_sheet_for_product(product_id: str, sheet_item_key: str) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    sik = to_str(sheet_item_key)
    if not sik:
        return {"ok": False, "error": "missing_sheet_item_key"}

    row, meta, err = _load_sheet_item(sik)
    if err:
        return {"ok": False, "error": err}

    st = _load_state(pid)
    st["ring_sheet_item_key"] = norm_item_key(sik)
    _save_state(pid, st)

    return {
        "ok": True,
        "product_id": pid,
        "ring_sheet_item_key": st["ring_sheet_item_key"],
        "sheet_item": build_item_detail_payload(_resolve_sheet_dataset_key() or "sheet", row, meta),
    }


def upsert_ring_item(product_id: str, ring_item: Dict[str, Any]) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    if not isinstance(ring_item, dict):
        return {"ok": False, "error": "invalid_ring_item"}

    line_id = to_str(ring_item.get("line_id"))
    if not line_id:
        return {"ok": False, "error": "missing_line_id"}

    st = _load_state(pid)

    if to_str(ring_item.get("sheet_item_key")):
        st["ring_sheet_item_key"] = norm_item_key(ring_item.get("sheet_item_key"))

    rings: List[Dict[str, Any]] = st.get("rings") or []
    found = False
    for i, r in enumerate(rings):
        if to_str(r.get("line_id")) == line_id:
            rings[i] = {**r, **ring_item}
            found = True
            break
    if not found:
        rings.append(ring_item)

    st["rings"] = rings
    _save_state(pid, st)

    return {"ok": True, "product_id": pid, "line_id": line_id, "count": len(rings)}


def set_rings_for_product(product_id: str, rings: List[Dict[str, Any]], *, ring_sheet_item_key: Optional[str] = None) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    st = _load_state(pid)

    if ring_sheet_item_key is not None:
        st["ring_sheet_item_key"] = norm_item_key(ring_sheet_item_key)

    st["rings"] = rings or []
    _save_state(pid, st)
    return {
        "ok": True,
        "product_id": pid,
        "count": len(st["rings"]),
        "ring_sheet_item_key": to_str(st.get("ring_sheet_item_key")),
    }


# =========================================================
# Plate/Gusset: state APIs (NEW)
# =========================================================

def upsert_plate_bracket_item(product_id: str, item: Dict[str, Any]) -> Dict[str, Any]:
    """
    item نمونه:
      {
        "line_id": "PLATE_1",
        "item_key": "نام کالا",
        "qty": 1,
        "kind": "plate" یا "gusset" (اختیاری),
        "laser_path_m_override": 3.2 (اختیاری)
      }
    """
    pid = (product_id or "").strip() or "default"
    st = _load_state(pid)
    return _upsert_plate_item_state(pid, st, item)


def set_plate_bracket_items_for_product(product_id: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    st = _load_state(pid)
    st["plate_bracket_items"] = items or []
    _save_state(pid, st)
    return {"ok": True, "product_id": pid, "count": len(st["plate_bracket_items"])}


# =========================================================
# ✅ ساخت رینگ‌های خودکار از روی PIPEها
#    + ✅ Pipe lookup by NAME
#    + ✅ Sheet default by NAME (DEFAULT_RING_SHEET_NAME) + user override
#    + ✅ ذخیره max_pipe_outer_d_mm برای پلیت
# =========================================================

def build_rings_from_pipes(
    product_id: str,
    pipes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    st = _load_state(pid)

    sik, sik_err = _ensure_ring_sheet_item_key(pid, st)
    if sik_err:
        return {"ok": False, "error": "missing_ring_sheet_item_key", "detail": sik_err}

    sheet_row, sheet_meta, err = _load_sheet_item(sik)
    if err:
        return {"ok": False, "error": err}

    sheet_th = _extract_sheet_thickness_mm(sheet_row, sheet_meta)
    if sheet_th is None or sheet_th <= 0:
        return {"ok": False, "error": "missing_sheet_thickness_mm"}

    pipes2 = [p for p in (pipes or []) if isinstance(p, dict) and to_str(p.get("line_kind")) == "pipe"]

    if len(pipes2) < 2:
        set_rings_for_product(pid, [], ring_sheet_item_key=sik)
        return {"ok": True, "product_id": pid, "count": 0, "note": "less_than_2_pipes"}

    ok_lookup, missing_names, lookup_err = _ensure_pipe_outer_d_mm_by_name(pipes2)
    if lookup_err:
        return {"ok": False, "error": lookup_err, "missing_pipe_names": missing_names}
    if missing_names:
        return {"ok": False, "error": "pipe_name_not_found", "missing_pipe_names": missing_names}

    rings: List[Dict[str, Any]] = []
    for i in range(len(pipes2) - 1):
        a = pipes2[i] or {}
        b = pipes2[i + 1] or {}

        od_a = to_float(a.get("outer_d_mm"), None)
        od_b = to_float(b.get("outer_d_mm"), None)
        if od_a is None or od_b is None or od_a <= 0 or od_b <= 0:
            continue

        outer_d = max(float(od_a), float(od_b))
        inner_d = min(float(od_a), float(od_b))

        qa = to_float(a.get("qty"), 1.0) or 1.0
        qb = to_float(b.get("qty"), 1.0) or 1.0
        qs = min(float(qa), float(qb))
        if qs <= 0:
            qs = 1.0

        rings.append({
            "line_id": f"AUTO_RING_{i+1}",
            "outer_d_mm": outer_d,
            "inner_d_mm": inner_d,
            "thickness_mm": float(sheet_th),
            "qty_sets": qs,
            "chain_mode": True,
            "lifts": 2.0,
        })

    # ✅ ذخیره بزرگ‌ترین قطر لوله برای لیزر پلیت
    try:
        max_od = 0.0
        for p in pipes2:
            od = to_float(p.get("outer_d_mm"), 0.0) or 0.0
            if float(od) > max_od:
                max_od = float(od)
        st["max_pipe_outer_d_mm"] = max_od
        _save_state(pid, st)
    except Exception:
        pass

    set_rings_for_product(pid, rings, ring_sheet_item_key=sik)
    return {
        "ok": True,
        "product_id": pid,
        "count": len(rings),
        "sheet_thickness_mm": sheet_th,
        "ring_sheet_item_key": sik,
        "max_pipe_outer_d_mm": to_float(st.get("max_pipe_outer_d_mm"), None),
    }


def sync_rings_from_bom_pipes(product_id: str, bom_lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    pipes = [x for x in (bom_lines or []) if isinstance(x, dict) and to_str(x.get("line_kind")) == "pipe"]
    return build_rings_from_pipes(product_id, pipes)


# =========================================================
# Build ring computed lines (costing) + chain laser rule
# =========================================================

def _build_ring_lines(product_id: str, state: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    pid = (product_id or "").strip() or "default"

    sik, sik_err = _ensure_ring_sheet_item_key(pid, state)
    if sik_err:
        return [], "missing_ring_sheet_item_key"

    sheet_row, sheet_meta, err = _load_sheet_item(sik)
    if err:
        return [], err

    sheet_ppk = _extract_sheet_price_per_kg(sheet_row, sheet_meta)
    if sheet_ppk is None or sheet_ppk < 0:
        return [], "missing_sheet_price_per_kg"

    sheet_th = _extract_sheet_thickness_mm(sheet_row, sheet_meta)
    if sheet_th is None or sheet_th <= 0:
        return [], "missing_sheet_thickness_mm"

    key_col = sheet_meta.get("key_col", "كد كالا")
    name_col = sheet_meta.get("name_col", "نام کالا")
    sheet_item_key = norm_item_key(sheet_row.get(key_col))
    sheet_item_name = to_str(sheet_row.get(name_col))

    laser_rows, _laser_err = _load_laser_rows()

    rings_spec: List[Dict[str, Any]] = []
    for r in (state.get("rings") or []):
        if not isinstance(r, dict):
            continue
        line_id = to_str(r.get("line_id"))
        if not line_id:
            continue

        rings_spec.append({
            "line_id": line_id,
            "outer_d_mm": to_float(r.get("outer_d_mm"), None),
            "inner_d_mm": to_float(r.get("inner_d_mm"), None),
            "thickness_mm": float(sheet_th),
            "qty_sets": to_float(r.get("qty_sets"), 1.0) or 1.0,
        })

    chained = ring_chain_laser_for_sequence(rings_spec)

    lines: List[Dict[str, Any]] = []
    for rr in chained:
        line_id = to_str(rr.get("line_id"))
        if not line_id:
            continue

        path_eff = rr.get("laser_path_mm_effective")
        lifts_eff = rr.get("effective_lifts")

        ln = ring_build_main_line(
            line_id=line_id,
            outer_d_mm=rr.get("outer_d_mm"),
            inner_d_mm=rr.get("inner_d_mm"),
            thickness_mm=rr.get("thickness_mm"),
            qty_sets=rr.get("qty_sets"),
            chain_mode=True,
            lifts=lifts_eff if lifts_eff is not None else 2.0,
            sheet_item_key=sheet_item_key,
            sheet_item_name=sheet_item_name,
            sheet_price_per_kg=sheet_ppk,
            laser_rows=laser_rows,
            laser_path_mm_effective=to_float(path_eff, None),
        )

        # debug-friendly
        ln["chain_cut_outer"] = rr.get("cut_outer")
        ln["chain_laser_path_mm_effective"] = rr.get("laser_path_mm_effective")
        ln["chain_effective_lifts"] = rr.get("effective_lifts")
        ln["chain_error"] = rr.get("chain_error")

        lines.append(ln)

    return lines, None


# =========================================================
# Get product lines (for UI)  ✅ merged ring + plate_bracket
# =========================================================

def get_product_lines(product_id: str) -> Dict[str, Any]:
    pid = (product_id or "").strip() or "default"
    st = _load_state(pid)

    ring_lines, ring_err = _build_ring_lines(pid, st)

    # ✅ plate/gusset lines
    plate_lines, plate_err = _build_plate_bracket_lines_from_state(
        pid, st,
        sheet_dataset_key=_resolve_sheet_dataset_key() or "sheet",
        laser_dataset_key=_resolve_laser_dataset_key() or "laser_cut",
    )

    # ✅ merge
    all_lines: List[Dict[str, Any]] = []
    if ring_lines:
        all_lines.extend(ring_lines)
    if plate_lines:
        all_lines.extend(plate_lines)

    # totals
    total_weight = _sum_weight(all_lines, "weight_kg")
    total_material = _sum_cost(all_lines, "material_cost")
    total_laser = _sum_cost(all_lines, "laser_cost")
    total_cost = total_material + total_laser

    # backward compatibility: ring-only totals (old UI)
    ring_sheet_total = _sum_cost(ring_lines, "material_cost")
    ring_laser_total = _sum_cost(ring_lines, "laser_cost")

    # groups
    groups: List[Dict[str, Any]] = []

    if ring_lines:
        groups.extend([
            {
                "line_kind": "ring_group",
                "group_kind": "ring",
                "group_id": "ring_group",
                "title": "رینگ",
                "total_cost": round(ring_sheet_total),
                "total_weight_kg": round(_sum_weight(ring_lines), 2),
                "children": ring_lines,
            },
            {
                "line_kind": "ring_group",
                "group_kind": "laser",
                "group_id": "laser_group",
                "title": "برش لیزر (رینگ)",
                "total_cost": round(ring_laser_total),
                "total_weight_kg": None,
                "children": ring_lines,
            },
        ])

    if plate_lines:
        groups.extend([
            {
                "line_kind": "plate_group",
                "group_kind": "plate_bracket",
                "group_id": "plate_material_group",
                "title": "پلیت / لچکی",
                "total_cost": round(_sum_cost(plate_lines, "material_cost")),
                "total_weight_kg": round(_sum_weight(plate_lines), 2),
                "children": plate_lines,
            },
            {
                "line_kind": "plate_group",
                "group_kind": "laser",
                "group_id": "plate_laser_group",
                "title": "برش لیزر (پلیت/لچکی)",
                "total_cost": round(_sum_cost(plate_lines, "laser_cost")),
                "total_weight_kg": None,
                "children": plate_lines,
            },
        ])

    errors: List[str] = []
    if ring_err:
        errors.append(to_str(ring_err))
    if plate_err:
        errors.append(to_str(plate_err))
    errors = [e for e in errors if e]

    return {
        "ok": (len(errors) == 0),
        "error": errors[0] if errors else None,
        "errors": errors,
        "product_id": pid,
        "state": {
            "ring_sheet_item_key": to_str(st.get("ring_sheet_item_key")),
            "rings_count": len(st.get("rings") or []),
            "max_pipe_outer_d_mm": to_float(st.get("max_pipe_outer_d_mm"), None),
            "plate_bracket_count": len(st.get("plate_bracket_items") or []),
        },
        "groups": groups,
        "lines": all_lines,
        "totals": {
            # ✅ new totals (ring + plate)
            "total_weight_kg": round(total_weight, 2) if all_lines else None,
            "total_material_cost": round(total_material) if all_lines else None,
            "total_laser_cost": round(total_laser) if all_lines else None,
            "total_cost": round(total_cost) if all_lines else None,

            # ✅ old fields (ring-only)
            "total_sheet_cost": round(ring_sheet_total) if ring_lines else None,
            "total_laser_cost_rings_only": round(ring_laser_total) if ring_lines else None,
            "total_cost_rings_only": round(ring_sheet_total + ring_laser_total) if ring_lines else None,
        },
    }


# =========================================================
# All-in-one catalog (اختیاری)
# =========================================================

def build_all_catalog(
    datasets: List[Tuple[str, List[Dict[str, Any]], Dict[str, Any]]],
    query: str = "",
    *,
    limit_per_dataset: int = 120,
    limit_total: int = 600,
) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    per_lim = _safe_limit(limit_per_dataset, default=120, max_cap=10000)
    total_lim = _safe_limit(limit_total, default=600, max_cap=20000)

    out: List[Dict[str, Any]] = []
    for dk, rows, meta in (datasets or []):
        dk_s = to_str(dk)
        if dk_s == "pipe":
            chunk = search_pipe_catalog(rows, meta, q, limit=per_lim)
        else:
            chunk = search_catalog(dk_s, rows, meta, q, limit=per_lim)

        out.extend(chunk)
        if len(out) >= total_lim:
            break

    return out[:total_lim]
