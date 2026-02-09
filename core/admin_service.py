# core/admin_service.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import csv
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Any

import pandas as pd

from core.keys import norm_item_key


# ================================
# مسیرها و فولدرها (بدون تغییر منطق)
# ================================

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_PATH = os.path.join(ROOT_DIR, "data")
BACKUP_PATH = os.path.join(DATA_PATH, "backups")
LOG_PATH = os.path.join(ROOT_DIR, "logs")
LOG_FILE = os.path.join(LOG_PATH, "admin_log.csv")

os.makedirs(DATA_PATH, exist_ok=True)
os.makedirs(BACKUP_PATH, exist_ok=True)
os.makedirs(LOG_PATH, exist_ok=True)


# ================================
# متادیتای فایل‌های اکسل مواد/عملیات
# ================================
"""
واحد همه قیمت‌ها: ریال
"""

FILES: Dict[str, Dict[str, Any]] = {
    # ---------------- عملیات ----------------
    "extrude": {
        "filename": "اکسترود.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["اجرت", "قیمت_روز"],
        "section": "operation_extrude",
        "label": "اکسترود",
        "weight_col": "وزن قطعه",
        "global_price_col": "قیمت_روز",
    },
    "diecast": {
        "filename": "دایکست.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["اجرت", "قیمت_روز"],
        "section": "operation_diecast",
        "label": "دایکست",
        "weight_col": "وزن قطعه",
        "global_price_col": "قیمت_روز",
    },
    "casting": {
        "filename": "ریخته گری.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["اجرت", "قیمت_هر_کیلو"],
        "section": "operation_casting",
        "label": "ریخته‌گری",
        "weight_col": "وزن قطعه",
        "global_price_col": "قیمت_هر_کیلو",
    },
    "kesheshi": {
        "filename": "کششی.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["اجرت", "قیمت_هر_کیلو"],
        "section": "operation_kesheshi",
        "label": "کششی",
        "weight_col": "وزن گرده",
        "global_price_col": "قیمت_هر_کیلو",
    },

    # ---------------- مقاطع / ورق ----------------
    "profile": {
        "filename": "پروفیل.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_کیلو"],
        "section": "material_profile",
        "label": "پروفیل",
        "pricing_mode": "by_thickness_category",
        "category_col": "دسته ضخامت",
        "weight_per_meter_col": "وزن هر متر",
    },
    "pipe": {
        "filename": "لوله.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_کیلو"],
        "section": "material_pipe",
        "label": "لوله",
        "pricing_mode": "by_thickness_category",
        "category_col": "دسته ضخامت",
        "weight_per_meter_col": "وزن هر متر",
    },
    "sheet": {
        "filename": "ورق.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_کیلو"],
        "section": "material_sheet",
        "label": "ورق",
        "pricing_mode": "by_thickness_category",
        "category_col": "دسته ضخامت",
    },

    # ---------------- سایر مواد ----------------
    "rebar": {
        "filename": "میلگرد.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_rebar",
        "label": "میلگرد",
    },
    "plastic_felt": {
        "filename": "پلاستیک و نمد.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_کیلو"],
        "section": "material_plastic_felt",
        "label": "پلاستیک و نمد",
    },
    "consumables": {
        "filename": "مصرفی.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_consumables",
        "label": "مصرفی",
    },
    "paint": {
        "filename": "رنگ.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_کیلو"],
        "section": "material_paint",
        "label": "رنگ",
    },
    "polycarbonate": {
        "filename": "پلیکربنات.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_polycarbonate",
        "label": "پلیکربنات",
    },
    "bubble": {
        "filename": "حباب.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_bubble",
        "label": "حباب",
    },
    "caps": {
        "filename": "درپوش لوله و پلاست.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_caps",
        "label": "درپوش لوله و پلاست",
    },
    "carton": {
        "filename": "کارتن.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_carton",
        "label": "کارتن",
    },
    "fasteners": {
        "filename": "پیچ+مهره+بلت+واشر+اتصالات.xlsx",
        "key_col": "كد كالا",
        "name_col": "نام کالا",
        "price_cols": ["قیمت_واحد"],
        "section": "material_fasteners",
        "label": "پیچ/مهره/اتصالات",
    },

    # ---------------- عملیات ویژه: برش لیزر ----------------
    "laser_cut": {
        "filename": "برش لیزر.xlsx",
        "key_col": "پارامتر",
        "name_col": "شرح",
        "price_cols": ["قیمت"],
        "section": "operation_laser_cut",
        "label": "برش لیزر",
    },
}


# ================================
# لاگ‌گذاری جزیی تغییرات (بدون تغییر رفتار)
# ================================

LOG_HEADERS = [
    "datetime",
    "user",
    "section",
    "file",
    "item_key",
    "item_name",
    "field",
    "old_value",
    "new_value",
]


def _init_log_file_if_needed() -> None:
    newfile = not os.path.exists(LOG_FILE)
    if newfile:
        with open(LOG_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(LOG_HEADERS)


def write_detailed_log(
    user: str,
    section: str,
    file: str,
    item_key: str,
    item_name: str,
    field: str,
    old_value: Any,
    new_value: Any,
) -> None:
    _init_log_file_if_needed()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row = [
        now,
        user or "system",
        section,
        file,
        str(item_key) if item_key is not None else "",
        str(item_name) if item_name is not None else "",
        field,
        "" if old_value is None else old_value,
        "" if new_value is None else new_value,
    ]
    with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(row)


def write_log(action: str, filename: str, user: str) -> None:
    write_detailed_log(
        user=user,
        section=action,
        file=filename,
        item_key="",
        item_name="",
        field="",
        old_value="",
        new_value="",
    )


# ================================
# توابع کمکی اکسل (بدون تغییر مسیرها)
# ================================

def _full_path(filename: str) -> str:
    return os.path.join(DATA_PATH, filename)


def backup_excel(filename: str) -> str:
    src = _full_path(filename)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.splitext(filename)[0]
    backup_name = f"{base}_{timestamp}.xlsx"
    dst = os.path.join(BACKUP_PATH, backup_name)

    if os.path.exists(src):
        df = pd.read_excel(src, engine="openpyxl")
        df.to_excel(dst, index=False, engine="openpyxl")
    else:
        pd.DataFrame().to_excel(dst, index=False, engine="openpyxl")
    return backup_name


def list_backups_for_key(key: str) -> List[str]:
    if key not in FILES:
        raise ValueError("کلید فایل نامعتبر است")

    filename = FILES[key]["filename"]
    prefix = os.path.splitext(filename)[0]

    if not os.path.exists(BACKUP_PATH):
        return []

    backups = sorted(
        [f for f in os.listdir(BACKUP_PATH) if f.startswith(prefix) and f.endswith(".xlsx")],
        reverse=True,
    )
    return backups


def restore_from_backup(key: str, backup_name: str, user: str) -> None:
    if key not in FILES:
        raise ValueError("کلید فایل نامعتبر است")

    filename = FILES[key]["filename"]
    main_file = _full_path(filename)
    backup_file = os.path.join(BACKUP_PATH, backup_name)

    if not os.path.exists(backup_file):
        raise FileNotFoundError("فایل بک‌آپ یافت نشد")

    backup_excel(filename)

    df = pd.read_excel(backup_file, engine="openpyxl")
    df.to_excel(main_file, index=False, engine="openpyxl")

    write_log(f"restore_{backup_name}", filename, user)

    # After restoring a backup, attempt to recompute affected archived products
    try:
        from core.archive_service import recompute_archives_for_dataset_update

        meta = FILES[key]
        changed_item_keys = []
        key_col = meta.get("key_col")
        name_col = meta.get("name_col")

        for _, row in df.iterrows():
            vals = []
            try:
                if key_col in df.columns:
                    vals.append(row.get(key_col))
            except Exception:
                pass
            try:
                if name_col in df.columns:
                    vals.append(row.get(name_col))
            except Exception:
                pass
            for raw in vals:
                if raw is None:
                    continue
                if isinstance(raw, float) and pd.isna(raw):
                    continue
                txt = str(raw).strip()
                if txt:
                    changed_item_keys.append(txt)

        if changed_item_keys:
            _ = recompute_archives_for_dataset_update(key, changed_item_keys)
    except Exception:
        # non-fatal; do not interrupt restore
        pass


# ================================
# خواندن و نرمال‌سازی جدول بر اساس key
# ================================

def load_table(key: str) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    if key not in FILES:
        raise ValueError("کلید فایل نامعتبر است")

    meta = FILES[key]
    filename = meta["filename"]
    key_col = meta["key_col"]
    name_col = meta["name_col"]
    filepath = _full_path(filename)

    df: Optional[pd.DataFrame] = None

    if os.path.exists(filepath):
        try:
            df = pd.read_excel(filepath, engine="openpyxl")
        except Exception as e:
            print(f"⚠️ خطا در خواندن {filename}: {e}")
            df = pd.DataFrame()
    else:
        backups = list_backups_for_key(key)
        if backups:
            try:
                df = pd.read_excel(os.path.join(BACKUP_PATH, backups[0]), engine="openpyxl")
            except Exception as e:
                print(f"⚠️ خطا در خواندن بک‌آپ {backups[0]} برای {filename}: {e}")
                df = pd.DataFrame()
        else:
            df = pd.DataFrame()

    if df is None:
        df = pd.DataFrame()

    ensure_defaults: Dict[str, Any] = meta.get("ensure_cols_defaults", {}) or {}
    for col, default in ensure_defaults.items():
        if col not in df.columns:
            df[col] = default

    if key_col not in df.columns:
        df[key_col] = None
    if name_col not in df.columns:
        df[name_col] = ""

    for col in meta.get("price_cols", []) or []:
        if col not in df.columns:
            df[col] = 0.0

    weight_col = meta.get("weight_col")
    if weight_col and weight_col not in df.columns:
        df[weight_col] = 0.0

    global_price_col = meta.get("global_price_col")
    if global_price_col and global_price_col not in df.columns:
        df[global_price_col] = 0.0

    cat_col = meta.get("category_col")
    if cat_col and cat_col not in df.columns:
        df[cat_col] = ""

    wpm_col = meta.get("weight_per_meter_col")
    if wpm_col and wpm_col not in df.columns:
        df[wpm_col] = 0.0

    if "آخرین_تغییر" not in df.columns:
        df["آخرین_تغییر"] = None
    if "آخرین_کاربر" not in df.columns:
        df["آخرین_کاربر"] = None

    return df, meta


# ================================
# نسخه ساده load_excel (سازگاری قدیمی)
# ================================

def load_excel(filename: str) -> Tuple[pd.DataFrame, str]:
    filepath = _full_path(filename)
    df: Optional[pd.DataFrame] = None
    source = "empty"

    try:
        if os.path.exists(filepath):
            df = pd.read_excel(filepath, engine="openpyxl")
            source = "main"
        else:
            backups = sorted(
                [f for f in os.listdir(BACKUP_PATH) if f.startswith(os.path.splitext(filename)[0])],
                reverse=True,
            )
            if backups:
                df = pd.read_excel(os.path.join(BACKUP_PATH, backups[0]), engine="openpyxl")
                source = "backup"
    except Exception as e:
        print(f"⚠️ خطا در خواندن {filename}: {e}")
        df = pd.DataFrame(columns=["نام", "واحد", "قیمت"])
        source = "error"

    if df is None or df.empty:
        df = pd.DataFrame(columns=["نام", "واحد", "قیمت"])
    else:
        col_map: Dict[str, str] = {}
        for col in df.columns:
            c = str(col).strip()
            if "نام" in c or "شرح" in c:
                col_map[col] = "نام"
            elif "واحد" in c:
                col_map[col] = "واحد"
            elif "قیمت" in c or "نرخ" in c or "price" in c.lower():
                col_map[col] = "قیمت"

        df.rename(columns=col_map, inplace=True)

        for needed in ["نام", "واحد", "قیمت"]:
            if needed not in df.columns:
                df[needed] = None

        df = df[["نام", "واحد", "قیمت"]]
        df["قیمت"] = pd.to_numeric(df["قیمت"], errors="coerce").fillna(0)

    return df, source


# ================================
# ذخیره با لاگ‌گذاری جزیی (بدون تغییر رفتار)
# ================================

def _normalize_value(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except TypeError:
        pass
    return v


def save_table(
    key: str,
    new_df: pd.DataFrame,
    user: str,
    old_df: Optional[pd.DataFrame] = None,
) -> None:
    if key not in FILES:
        raise ValueError("کلید فایل نامعتبر است")

    meta = FILES[key]
    filename = meta["filename"]
    key_col = meta["key_col"]
    name_col = meta["name_col"]
    price_cols = meta.get("price_cols", []) or []
    section = meta.get("section", key)

    weight_col = meta.get("weight_col")
    global_price_col = meta.get("global_price_col")

    log_cols = list(price_cols)
    if weight_col and weight_col not in log_cols:
        log_cols.append(weight_col)
    if global_price_col and global_price_col not in log_cols:
        log_cols.append(global_price_col)

    if key_col not in new_df.columns:
        raise ValueError(f"ستون شناسه '{key_col}' در دیتافریم جدید وجود ندارد.")
    if name_col not in new_df.columns:
        new_df[name_col] = ""

    for col in log_cols:
        if col not in new_df.columns:
            new_df[col] = 0.0

    if "آخرین_تغییر" not in new_df.columns:
        new_df["آخرین_تغییر"] = None
    if "آخرین_کاربر" not in new_df.columns:
        new_df["آخرین_کاربر"] = None

    if old_df is None and os.path.exists(_full_path(filename)):
        old_df = pd.read_excel(_full_path(filename), engine="openpyxl")
    elif old_df is None:
        old_df = pd.DataFrame(columns=new_df.columns)

    old_idx = None
    if old_df is not None and (not old_df.empty) and key_col in old_df.columns:
        try:
            old_idx = old_df.set_index(key_col, drop=False)
        except Exception:
            old_idx = None

    backup_excel(filename)

    changed_row_indices = set()

    for i, new_row in new_df.iterrows():
        item_key = new_row.get(key_col, None)
        item_name = new_row.get(name_col, "")

        old_row = None
        if old_idx is not None and item_key in old_idx.index:
            old_row = old_idx.loc[item_key]
            if isinstance(old_row, pd.DataFrame):
                old_row = old_row.iloc[0]
        elif old_df is not None and i < len(old_df):
            old_row = old_df.iloc[i]

        row_changed = False

        for field in log_cols:
            new_val = _normalize_value(new_row.get(field, None))
            old_val = None
            if old_row is not None:
                try:
                    old_val = _normalize_value(old_row.get(field, None))
                except Exception:
                    old_val = None

            if old_val != new_val:
                row_changed = True
                write_detailed_log(
                    user=user,
                    section=section,
                    file=filename,
                    item_key=item_key,
                    item_name=item_name,
                    field=field,
                    old_value=old_val,
                    new_value=new_val,
                )

        if row_changed:
            changed_row_indices.add(i)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for i in changed_row_indices:
        new_df.at[i, "آخرین_تغییر"] = now_str
        new_df.at[i, "آخرین_کاربر"] = user or "system"

    new_df.to_excel(_full_path(filename), index=False, engine="openpyxl")

    # If price-related rows changed, attempt to update affected archives
    try:
        from core.archive_service import recompute_archives_for_dataset_update
        changed_item_keys = []
        for i in changed_row_indices:
            vals = []
            try:
                vals.append(new_df.at[i, key_col])
            except Exception:
                pass
            try:
                vals.append(new_df.at[i, name_col])
            except Exception:
                pass
            for raw in vals:
                if raw is None:
                    continue
                if isinstance(raw, float) and pd.isna(raw):
                    continue
                txt = str(raw).strip()
                if txt:
                    changed_item_keys.append(txt)
        if changed_item_keys:
            _ = recompute_archives_for_dataset_update(key, changed_item_keys)
    except Exception:
        # non-fatal; don't block save
        pass


# ======================================================================
# ✅ API helpers
# ======================================================================

def list_datasets_meta() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for k, m in FILES.items():
        out.append(
            {
                "key": k,
                "label": m.get("label", k),
                "filename": m.get("filename", ""),
                "pricing_mode": m.get("pricing_mode", "per_row"),
                "section": m.get("section", k),
                "category_col": m.get("category_col"),
                "weight_per_meter_col": m.get("weight_per_meter_col"),
            }
        )
    return out


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None:
            return default
        if isinstance(v, str) and not v.strip():
            return default
        x = float(v)
        try:
            if pd.isna(x):
                return default
        except Exception:
            pass
        return x
    except Exception:
        return default


def _safe_str(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    return str(v)


def _pick_unit_price_from_row(meta: Dict[str, Any], row: pd.Series) -> float:
    # عملیات وزنی: قیمت نهایی = وزن × قیمت هر کیلو + اجرت
    weight_col = meta.get("weight_col")
    global_price_col = meta.get("global_price_col")
    price_cols = meta.get("price_cols", []) or []

    if weight_col and global_price_col:
        weight = _safe_float(row.get(weight_col, 0.0), 0.0)
        global_price = _safe_float(row.get(global_price_col, 0.0), 0.0)

        wage_col = None
        for col in price_cols:
            if col != global_price_col:
                wage_col = col
                break
        wage = _safe_float(row.get(wage_col, 0.0), 0.0) if wage_col else 0.0

        return (weight * global_price) + wage

    if price_cols:
        return _safe_float(row.get(price_cols[0], 0.0), 0.0)
    return 0.0


def _jsonable(v: Any) -> Any:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except Exception:
        pass

    if hasattr(v, "isoformat"):
        try:
            return v.isoformat()
        except Exception:
            pass

    try:
        import numpy as np  # noqa: F401
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            return float(v)
    except Exception:
        pass

    return v


def _row_to_raw(row: pd.Series) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for col in row.index:
        out[str(col)] = _jsonable(row.get(col))
    return out


def get_dataset_items_for_api(key: str) -> Dict[str, Any]:
    """
    سبک برای dropdown/search

    ✅ خروجی items علاوه بر unit_price، برای برخی دیتاست‌ها فیلدهای کمکی هم دارد:
    - pipe/profile: weight_per_m, category
    - sheet: category
    - plate_bracket: thickness_mm, weight_kg, dims_text, thickness_category, perimeter_mm
    """
    if key not in FILES:
        return {"ok": False, "error": "dataset_key نامعتبر است"}

    df, meta = load_table(key)
    key_col = meta["key_col"]
    name_col = meta["name_col"]

    cat_col = meta.get("category_col")
    wpm_col = meta.get("weight_per_meter_col")
    weight_col = meta.get("weight_col")
    global_price_col = meta.get("global_price_col")

    items: List[Dict[str, Any]] = []
    if df is not None and not df.empty:
        for _, row in df.iterrows():
            item_key = _safe_str(row.get(key_col, "")).strip()
            item_name = _safe_str(row.get(name_col, "")).strip()

            if not item_key and item_name:
                item_key = item_name

            if not item_key and not item_name:
                continue

            it: Dict[str, Any] = {
                "dataset_key": key,
                "dataset_label": meta.get("label", key),
                "item_key": item_key,
                "item_name": item_name or item_key,
                "unit_price": _pick_unit_price_from_row(meta, row),
                "pricing_mode": meta.get("pricing_mode", "per_row"),
            }

            if cat_col:
                it["category"] = _safe_str(row.get(cat_col, "")).strip()

            if wpm_col:
                it["weight_per_m"] = _safe_float(row.get(wpm_col, 0.0), 0.0)

            if weight_col:
                it["weight_piece_kg"] = _safe_float(row.get(weight_col, 0.0), 0.0)

            if global_price_col:
                it["global_price_per_kg"] = _safe_float(row.get(global_price_col, 0.0), 0.0)

            items.append(it)

    return {
        "ok": True,
        "meta": {
            "key": key,
            "label": meta.get("label", key),
            "pricing_mode": meta.get("pricing_mode", "per_row"),
            "filename": meta.get("filename", ""),
            "category_col": meta.get("category_col"),
            "weight_per_meter_col": meta.get("weight_per_meter_col"),
            "weight_col": meta.get("weight_col"),
            "global_price_col": meta.get("global_price_col"),
        },
        "items": items,
    }


def _find_row_by_key(df: pd.DataFrame, key_col: str, item_key: str) -> Optional[pd.Series]:
    if df is None or df.empty:
        return None
    if key_col not in df.columns:
        return None

    needle_raw = _safe_str(item_key).strip()
    if not needle_raw:
        return None

    needle_norm = norm_item_key(needle_raw)

    try:
        series = df[key_col].astype(str).str.strip()

        hit = df[series == needle_raw]
        if not hit.empty:
            return hit.iloc[0]

        series_norm = series.map(norm_item_key)
        hit2 = df[series_norm == needle_norm]
        if not hit2.empty:
            return hit2.iloc[0]

        return None
    except Exception:
        for _, r in df.iterrows():
            val = _safe_str(r.get(key_col, "")).strip()
            if val == needle_raw:
                return r
            if norm_item_key(val) == needle_norm:
                return r
        return None


def _guess_pipe_fields(row: pd.Series) -> Dict[str, Any]:
    out = {"outer_d_mm": None, "thickness_mm": None, "size_text": "", "category": ""}

    for col in row.index:
        c = _safe_str(col).strip().lower()
        val = row.get(col, None)

        if out["outer_d_mm"] is None:
            if ("od" in c) or ("قطر" in c and ("خارج" in c or "بیرون" in c)):
                x = _safe_float(val, 0.0)
                out["outer_d_mm"] = x if x > 0 else None

        if out["thickness_mm"] is None:
            if ("thickness" in c) or ("ضخامت" in c):
                x = _safe_float(val, 0.0)
                out["thickness_mm"] = x if x > 0 else None

        if not out["size_text"]:
            if ("size" in c) or ("سایز" in c):
                out["size_text"] = _safe_str(val).strip()

        if not out["category"]:
            if ("دسته" in c) or ("category" in c):
                out["category"] = _safe_str(val).strip()

    return out


def get_item_detail_for_api(dataset_key: str, item_key: str, include_raw: bool = True) -> Dict[str, Any]:
    """
    ✅ جزئیات آیتم:
    - base fields
    - فیلدهای ویژه‌ی pipe/profile/sheet/operations/plate_bracket
    - raw (کل ستون‌ها) اگر include_raw=True
    """
    if dataset_key not in FILES:
        return {"ok": False, "error": "dataset_key نامعتبر است"}

    df, meta = load_table(dataset_key)
    key_col = meta["key_col"]
    name_col = meta["name_col"]

    row = _find_row_by_key(df, key_col, item_key)
    if row is None:
        try:
            row = _find_row_by_key(df, name_col, item_key)
        except Exception:
            row = None

    if row is None:
        return {"ok": False, "error": "آیتم یافت نشد"}

    base: Dict[str, Any] = {
        "ok": True,
        "dataset_key": dataset_key,
        "dataset_label": meta.get("label", dataset_key),
        "item_key": _safe_str(row.get(key_col, "")).strip() or _safe_str(row.get(name_col, "")).strip(),
        "item_name": _safe_str(row.get(name_col, "")).strip() or _safe_str(row.get(key_col, "")).strip(),
        "unit_price": _pick_unit_price_from_row(meta, row),
        "pricing_mode": meta.get("pricing_mode", "per_row"),
        "filename": meta.get("filename", ""),
    }

    price_cols = meta.get("price_cols", []) or []
    if dataset_key in ("pipe", "profile", "sheet", "paint", "plastic_felt") and price_cols:
        base["price_per_kg"] = _safe_float(row.get(price_cols[0], 0.0), 0.0)

    wpm_col = meta.get("weight_per_meter_col")
    if wpm_col:
        base["weight_per_m"] = _safe_float(row.get(wpm_col, 0.0), 0.0)

    cat_col = meta.get("category_col")
    if cat_col:
        base["category"] = _safe_str(row.get(cat_col, "")).strip()

    weight_col = meta.get("weight_col")
    if weight_col:
        base["weight_piece_kg"] = _safe_float(row.get(weight_col, 0.0), 0.0)

    gp_col = meta.get("global_price_col")
    if gp_col:
        base["global_price_per_kg"] = _safe_float(row.get(gp_col, 0.0), 0.0)

    if dataset_key == "pipe":
        guessed = _guess_pipe_fields(row)
        base["outer_d_mm"] = guessed.get("outer_d_mm")
        base["thickness_mm"] = guessed.get("thickness_mm")
        base["size_text"] = guessed.get("size_text", "") or ""
        if not base.get("category"):
            base["category"] = guessed.get("category", "") or ""

    if include_raw:
        base["raw"] = _row_to_raw(row)

    return base
