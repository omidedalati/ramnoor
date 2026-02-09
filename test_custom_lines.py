# test_plate_bracket_backend_only.py
# Run: python test_plate_bracket_backend_only.py
#
# Goal:
# - ZERO manual geometry/weight/cost math in this script
# - Use ONLY backend functions:
#   * load_table (admin_service)
#   * build_plate_bracket_lines (plate_bracket)
#   * upsert_plate_bracket_item_into_state (plate_bracket)
#   * _load_state/_save_state (custom_product_state)
#
# What it tests:
# - User selects 2 items from plate_bracket dataset:
#   1) "پلیت 40*40 ضخامت 25 میل"
#   2) "لچکی 9*20 ضخامت 8 میل"
# - Backend must compute everything:
#   * detect kind (plate vs gusset)
#   * sheet price by thickness category
#   * weight/material/laser costs using real datasets
# - Script only prints results.

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from core.admin_service import FILES, load_table
from core.common import to_str
from project_root.core.custom_product_state import _load_state, _save_state
from core.plate_bracket import (
    PLATE_BRACKET_DATASET_KEY,
    build_plate_bracket_lines,
    upsert_plate_bracket_item_into_state,
)

# ----------------------------
# Targets (user selection)
# ----------------------------
PLATE_NAME = "پلیت 40*40 ضخامت 25 میل"
GUSSET_NAME = "لچکی 9*20 ضخامت 8 میل"

# Dataset keys (must exist in FILES)
SHEET_DATASET_KEY = "sheet"
LASER_DATASET_KEY = "laser_cut"

# Product ID for persisted state
PRODUCT_ID = "TST-PLATE-BRACKET"

# Optional: simulate a pipe OD so plate rule adds circumference (if your backend uses it)
MAX_PIPE_OUTER_D_MM = 0.0


# ----------------------------
# Minimal helpers (NO business math)
# ----------------------------
def unwrap_load_table(ret: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Normalizes load_table output into:
      rows: list[dict], meta: dict
    """
    if isinstance(ret, tuple) and len(ret) >= 2:
        df_or_rows = ret[0]
        meta = ret[1] if isinstance(ret[1], dict) else {}
    else:
        df_or_rows = ret
        meta = {}

    if hasattr(df_or_rows, "to_dict"):  # pandas DataFrame
        rows = df_or_rows.to_dict("records")
    elif isinstance(df_or_rows, list):
        rows = df_or_rows
    else:
        raise RuntimeError(f"load_table(...) output not recognized. Got: {type(df_or_rows)}")

    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise RuntimeError(f"load_table(...) did not return list[dict]. rows_type={type(rows)}")

    if not isinstance(meta, dict):
        meta = {}

    return rows, meta


def normalize_ws(s: str) -> str:
    return " ".join((s or "").strip().split())


def find_row_by_item_name(rows: List[Dict[str, Any]], meta: Dict[str, Any], wanted_name: str) -> Dict[str, Any]:
    """
    Find by meta.name_col; fallback to contains.
    (Selection helper only; not business logic.)
    """
    name_col = meta.get("name_col", "نام کالا")
    wanted = normalize_ws(wanted_name)

    # exact
    for r in rows:
        if normalize_ws(str(r.get(name_col, ""))) == wanted:
            return r

    # contains
    for r in rows:
        v = normalize_ws(str(r.get(name_col, "")))
        if wanted and wanted in v:
            return r

    sample = [normalize_ws(str(rr.get(name_col, ""))) for rr in rows[:25]]
    raise RuntimeError(
        f"Could not find item by name.\n"
        f"dataset_label={meta.get('label')}  name_col={name_col}\n"
        f"wanted_name={wanted_name}\n"
        f"sample_names(first25)={sample}"
    )


def fmt_money(v: Any) -> str:
    try:
        x = float(v)
        return f"{x:,.0f}"
    except Exception:
        return str(v)


def fmt_float(v: Any, nd: int = 6) -> str:
    try:
        x = float(v)
        return f"{x:.{nd}f}"
    except Exception:
        return str(v)


# ----------------------------
# Main
# ----------------------------
def main() -> None:
    # 0) Sanity checks (datasets must exist)
    for dk in (PLATE_BRACKET_DATASET_KEY, SHEET_DATASET_KEY, LASER_DATASET_KEY):
        if dk not in FILES:
            raise RuntimeError(f"FILES missing dataset_key='{dk}'")

    # 1) Load datasets metadata (for reporting) + plate_bracket rows (for name->key resolution)
    pb_rows, pb_meta = unwrap_load_table(load_table(PLATE_BRACKET_DATASET_KEY))
    _sheet_rows, sheet_meta = unwrap_load_table(load_table(SHEET_DATASET_KEY))
    _laser_rows, laser_meta = unwrap_load_table(load_table(LASER_DATASET_KEY))

    pb_name_col = pb_meta.get("name_col", "نام کالا")
    pb_key_col = pb_meta.get("key_col") or pb_name_col  # fallback: in many PB sheets, key==name

    # 2) Resolve the two user selections from plate_bracket dataset
    plate_row = find_row_by_item_name(pb_rows, pb_meta, PLATE_NAME)
    gusset_row = find_row_by_item_name(pb_rows, pb_meta, GUSSET_NAME)

    plate_item_key = normalize_ws(str(plate_row.get(pb_key_col, "")))
    gusset_item_key = normalize_ws(str(gusset_row.get(pb_key_col, "")))

    if not plate_item_key or not gusset_item_key:
        raise RuntimeError(
            "plate/gusset item_key is blank.\n"
            f"pb_key_col={pb_key_col!r}\n"
            f"plate_item_key={plate_item_key!r}\n"
            f"gusset_item_key={gusset_item_key!r}\n"
        )

    # 3) Reset state (deterministic)
    st0 = _load_state(PRODUCT_ID) or {}
    st0["plate_bracket_items"] = []
    st0["max_pipe_outer_d_mm"] = float(MAX_PIPE_OUTER_D_MM)
    _save_state(PRODUCT_ID, st0)

    # 4) Upsert two items into state using real backend helper (it saves itself)
    st = _load_state(PRODUCT_ID) or {}

    up1 = upsert_plate_bracket_item_into_state(
        PRODUCT_ID,
        st,
        {
            "line_id": "PB_PLATE_1",
            "item_key": plate_item_key,
            "qty": 1,
        },
    )

    st = _load_state(PRODUCT_ID) or {}
    up2 = upsert_plate_bracket_item_into_state(
        PRODUCT_ID,
        st,
        {
            "line_id": "PB_GUSSET_1",
            "item_key": gusset_item_key,
            "qty": 1,
        },
    )

    st = _load_state(PRODUCT_ID) or {}

    # 5) Build computed lines (ALL business logic inside backend)
    lines, err = build_plate_bracket_lines(
        PRODUCT_ID,
        st,
        sheet_dataset_key=SHEET_DATASET_KEY,
        laser_dataset_key=LASER_DATASET_KEY,
    )

    # ----------------------------
    # Report
    # ----------------------------
    print("\n=== BACKEND-ONLY PLATE+GUSSET TEST (NO RINGS) ===\n")

    print("[DATASET SOURCES]")
    print(f"  PLATE_BRACKET dataset_key = '{PLATE_BRACKET_DATASET_KEY}'  label={pb_meta.get('label')}")
    print(f"  SHEET        dataset_key = '{SHEET_DATASET_KEY}'          label={sheet_meta.get('label')}")
    print(f"  LASER        dataset_key = '{LASER_DATASET_KEY}'          label={laser_meta.get('label')}")
    print("")

    print("[USER SELECTION] (resolved from plate_bracket dataset)")
    print(f"  name_col={pb_name_col!r}  key_col={pb_key_col!r}")
    print(f"  1) wanted='{PLATE_NAME}'  -> item_key='{plate_item_key}'")
    print(f"  2) wanted='{GUSSET_NAME}' -> item_key='{gusset_item_key}'")
    print(f"  max_pipe_outer_d_mm (state) = {fmt_float(st.get('max_pipe_outer_d_mm'), 2)}")
    print(f"  upsert_1={up1}  upsert_2={up2}")
    print("")

    if err:
        print(f"[BUILD ERROR] err={err}")
        print("DONE.\n")
        return

    if not lines:
        print("[RESULT] No lines returned (empty). Check state['plate_bracket_items'] and dataset rows.")
        print(f"  state.plate_bracket_items={st.get('plate_bracket_items')}")
        print("DONE.\n")
        return

    total_w = 0.0
    total_mat = 0.0
    total_laser = 0.0

    print("[LINES] (computed by core.plate_bracket.build_plate_bracket_lines)")
    for i, ln in enumerate(lines, start=1):
        print(f"\n  --- Line #{i} ---")
        print(f"  line_id       = {to_str(ln.get('line_id'))}")
        print(f"  item_kind     = {to_str(ln.get('item_kind'))}   (plate | gusset)")
        print(f"  item_key      = {to_str(ln.get('item_key'))}")
        print(f"  item_name     = {to_str(ln.get('item_name'))}")
        print(f"  qty           = {to_str(ln.get('qty'))}")

        print("\n  [THICKNESS / CATEGORY]")
        print(f"  thickness_mm       = {to_str(ln.get('thickness_mm'))}")
        print(f"  thickness_category = {to_str(ln.get('thickness_category'))}")
        print(f"  dims               = {to_str(ln.get('dims'))}")

        print("\n  [WEIGHT / MATERIAL]")
        print(f"  weight_kg_each     = {to_str(ln.get('weight_kg_each'))}")
        print(f"  weight_kg          = {to_str(ln.get('weight_kg'))}")
        print(f"  sheet_price_per_kg = {to_str(ln.get('sheet_price_per_kg'))}")
        print(f"  material_cost      = {fmt_money(ln.get('material_cost'))} Rials")

        print("\n  [LASER]")
        print(f"  laser_price_per_m  = {to_str(ln.get('laser_price_per_m'))}")
        print(f"  laser_lifts        = {to_str(ln.get('laser_lifts'))}")
        print(f"  laser_path_m       = {to_str(ln.get('laser_path_m'))}  (editable={to_str(ln.get('laser_path_editable'))})")
        print(f"  laser_cost         = {fmt_money(ln.get('laser_cost'))} Rials")

        comps = ln.get("laser_path_components_mm") or {}
        print("\n  [LASER PATH COMPONENTS] (debug)")
        print(f"  perimeter_mm          = {to_str(comps.get('perimeter_mm'))}")
        print(f"  pipe_circumference_mm = {to_str(comps.get('pipe_circumference_mm'))}")
        print(f"  max_pipe_outer_d_mm   = {to_str(comps.get('max_pipe_outer_d_mm'))}")

        errs = ln.get("errors") or []
        if errs:
            print("\n  [WARN/ERRORS]")
            for e in errs:
                print(f"  - {e}")

        # Totals (aggregation only; no business logic)
        try:
            total_w += float(ln.get("weight_kg") or 0.0)
        except Exception:
            pass
        try:
            total_mat += float(ln.get("material_cost") or 0.0)
        except Exception:
            pass
        try:
            total_laser += float(ln.get("laser_cost") or 0.0)
        except Exception:
            pass

    print("\n[TOTAL] (aggregation only)")
    print(f"  total_weight_kg = {fmt_float(total_w, 6)}")
    print(f"  total_material  = {fmt_money(total_mat)} Rials")
    print(f"  total_laser     = {fmt_money(total_laser)} Rials")
    print(f"  grand_total     = {fmt_money(total_mat + total_laser)} Rials")
    print("\nDONE.\n")


if __name__ == "__main__":
    main()
