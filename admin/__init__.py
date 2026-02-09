from flask import Blueprint, render_template, request, redirect, url_for, session, flash
import os
import re
from datetime import datetime
from typing import Any, Dict, Optional
import pandas as pd

from core.common import TZ_UTC_PLUS_0330, now_utc_plus_0330
from core.admin_service import (
    FILES,
    DATA_PATH,
    load_table,
    save_table,
    list_backups_for_key,
    restore_from_backup,
    LOG_FILE,
)

# ----------------------------------------
#  تعریف Blueprint بخش ادمین
# ----------------------------------------
admin_bp = Blueprint(
    "admin",          # endpoint ها: admin.admin_panel و ...
    __name__,
)


# ----------------------------------------
#  کمک‌کننده: فقط ادمین اجازه دارد
# ----------------------------------------
def require_admin():
    """اگر نقش ادمین نبود، بفرست به لاگین."""
    if session.get("role") != "admin":
        return redirect(url_for("login"))
    return None


# ----------------------------------------
#  Helpers (normalize / parse / status)
# ----------------------------------------
_DIGIT_MAP = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

_SEARCH_TRANSLATION = dict(_DIGIT_MAP)
_SEARCH_TRANSLATION.update({
    ord("ي"): "ی",
    ord("ى"): "ی",
    ord("ك"): "ک",
    ord("ة"): "ه",
    ord("ۀ"): "ه",
    ord("ؤ"): "و",
    ord("أ"): "ا",
    ord("إ"): "ا",
    ord("آ"): "ا",
    ord("ـ"): "",
    ord("\u200c"): "",  # ZWNJ
    ord("\u00a0"): " ",  # NBSP -> space
})

_SEARCH_STRIP_RE = re.compile(r"[^0-9a-z\u0600-\u06FF]+")


def _normalize_search_text(text: str) -> str:
    txt = (text or "").strip().lower()
    if not txt:
        return ""
    txt = txt.translate(_SEARCH_TRANSLATION)
    txt = _SEARCH_STRIP_RE.sub("", txt)
    return txt


def _parse_number(raw: Any) -> float:
    s = "" if raw is None else str(raw)
    s = (
        s.translate(_DIGIT_MAP)
        .replace(",", "")
        .replace("٬", "")
        .replace("٫", ".")
        .strip()
    )
    if s == "":
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _get_update_rule_days(key: str) -> Optional[int]:
    if key in ("profile", "pipe", "sheet"):
        return 3
    if key in ("extrude", "diecast", "casting", "kesheshi"):
        return 7
    if key in ("consumables",):
        return None
    return 30


def _build_files_with_status(files: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    # Keep values naive for compatibility in templates, but based on UTC+03:30.
    now = now_utc_plus_0330().replace(tzinfo=None)
    out: Dict[str, Dict[str, Any]] = {}
    for key, meta in files.items():
        m = dict(meta)
        rule_days = _get_update_rule_days(key)
        m["update_rule_days"] = rule_days

        filename = meta.get("filename")
        last_dt = None
        if filename:
            path = os.path.join(DATA_PATH, filename)
            if os.path.exists(path):
                try:
                    last_dt = datetime.fromtimestamp(os.path.getmtime(path), tz=TZ_UTC_PLUS_0330).replace(tzinfo=None)
                except Exception:
                    last_dt = None
        m["last_update_at"] = last_dt

        if rule_days is None:
            m["update_state"] = "no_alarm"
            m["update_due"] = None
            m["days_since_update"] = None
            m["days_until_due"] = None
        elif last_dt is None:
            m["update_state"] = "unknown"
            m["update_due"] = None
            m["days_since_update"] = None
            m["days_until_due"] = None
        else:
            days_since = max(0, (now - last_dt).days)
            m["days_since_update"] = days_since
            days_until = rule_days - days_since
            m["days_until_due"] = days_until
            if days_since >= rule_days:
                m["update_due"] = True
                m["update_state"] = "overdue"
            elif days_until <= 1:
                m["update_due"] = False
                m["update_state"] = "due_soon"
            else:
                m["update_due"] = False
                m["update_state"] = "ok"

        out[key] = m
    return out


# ----------------------------------------
#  صفحه اصلی پنل ادمین  =>  GET /admin/
# ----------------------------------------
@admin_bp.route("/")
def admin_panel():
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    files_view = _build_files_with_status(FILES)
    return render_template("admin/admin.html", files=files_view)


# ----------------------------------------
#  ویرایش قیمت‌ها / اجرت‌ها برای یک دیتاست
#  GET/POST /admin/edit/<key>
#  (هماهنگ با admin/edit.html جدید)
# ----------------------------------------
@admin_bp.route("/edit/<key>", methods=["GET", "POST"])
def admin_edit(key):
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    if key not in FILES:
        return "کلید نامعتبر.", 404

    # خواندن جدول و متادیتا
    df, meta = load_table(key)
    price_cols = meta.get("price_cols", [])
    main_price_col = price_cols[0] if price_cols else None

    # حالت‌های مختلف قیمت‌گذاری
    pricing_mode = meta.get("pricing_mode")  # None یا 'by_thickness_category'
    category_col = meta.get("category_col")
    weight_per_meter_col = meta.get("weight_per_meter_col")  # برای پروفیل/لوله

    # برای عملیات (اکسترود / ریخته‌گری / کششی)
    op_weight_col = meta.get("weight_col")          # وزن قطعه / وزن گرده
    global_price_col = meta.get("global_price_col") # قیمت هر یک کیلو (سراسری)

    # آیا این دیتاست از نوع "عملیات با وزن + قیمت هر کیلو" است؟
    operation_mode = bool(op_weight_col and global_price_col)

    # ستون اجرت برای عملیات (غیر از ستون قیمت هر کیلو)
    op_wage_col = None
    if price_cols and global_price_col:
        for col in price_cols:
            if col != global_price_col:
                op_wage_col = col
                break
        # اگر همه price_cols برابر global_price_col شدند، از اولین استفاده کن
        if op_wage_col is None:
            op_wage_col = price_cols[0] if price_cols else None

    message = None

    # ---------------------------
    #  POST – ذخیره تغییرات
    # ---------------------------
    if request.method == "POST":
        # حالت دسته‌ای (پروفیل / لوله / ورق)
        if pricing_mode == "by_thickness_category" and main_price_col and category_col:
            cat_names = request.form.getlist("cat_name")
            cat_prices = request.form.getlist("cat_price")

            old_df = df.copy()

            for cat, price_str in zip(cat_names, cat_prices):
                cat = (cat or "").strip()
                if not cat:
                    continue
                value = _parse_number(price_str)

                # اعمال قیمت به تمام ردیف‌های این دسته ضخامت
                mask = df[category_col].astype(str).str.strip() == cat
                df.loc[mask, main_price_col] = value

            save_table(key, df, user=session.get("user", "system"), old_df=old_df)
            message = "✅ قیمت دسته‌های ضخامت ذخیره شد."

        # حالت عملیات با وزن و قیمت هر کیلو (اکسترود / ریخته‌گری / کششی)
        elif operation_mode and op_wage_col:
            old_df = df.copy()

            # قیمت هر یک کیلو (سراسری) – بالای صفحه
            global_price_str = request.form.get("global_price", "").strip()
            global_price_val = _parse_number(global_price_str)

            if global_price_col in df.columns:
                df[global_price_col] = global_price_val

            # لیست وزن‌ها و اجرت‌ها از فرم
            weights = request.form.getlist("row_weight")
            wages = request.form.getlist("row_wage")

            # به ترتیب ردیف‌ها، وزن و اجرت را اعمال کن
            for idx in range(len(df)):
                # وزن
                if idx < len(weights):
                    w_str = weights[idx]
                    w_val = _parse_number(w_str)
                    if op_weight_col in df.columns:
                        df.at[idx, op_weight_col] = w_val

                # اجرت (عدد ثابت برای هر قطعه)
                if idx < len(wages) and op_wage_col in df.columns:
                    wage_str = wages[idx]
                    wage_val = _parse_number(wage_str)
                    df.at[idx, op_wage_col] = wage_val

            save_table(key, df, user=session.get("user", "system"), old_df=old_df)
            message = "✅ تغییرات ذخیره شد."

        # حالت عادی (قیمت ردیف‌به‌ردیف ساده)
        else:
            if not price_cols:
                flash("این دیتاست ستون قیمتی برای ویرایش ندارد.", "warning")
            else:
                main_price_col = price_cols[0]
                old_df = df.copy()
                new_prices = request.form.getlist("price")

                for idx, price_str in enumerate(new_prices):
                    value = _parse_number(price_str)
                    if idx < len(df):
                        df.at[idx, main_price_col] = value

                save_table(key, df, user=session.get("user", "system"), old_df=old_df)
                message = "✅ تغییرات ذخیره شد."

    # ---------------------------
    #  آماده‌سازی داده برای نمایش در تمپلیت
    # ---------------------------
    rows = df.to_dict(orient="records")
    category_rows = []
    computed_rows = rows  # چیزی که به تمپلیت می‌دهیم
    global_price_value = 0.0

    # حالت دسته‌ای (پروفیل / لوله / ورق)
    if pricing_mode == "by_thickness_category" and main_price_col and category_col:
        # لیست همه دسته‌های ضخامت
        cats = (
            df[category_col]
            .dropna()
            .astype(str)
            .apply(lambda x: x.strip())
            .unique()
            .tolist()
        )
        cats = sorted([c for c in cats if c])

        # قیمت فعلی هر دسته (بر اساس اولین ردیف)
        cat_price_map = {}
        for c in cats:
            subset = df[df[category_col].astype(str).str.strip() == c]
            if not subset.empty and main_price_col in subset.columns:
                val = subset[main_price_col].dropna()
                price_val = float(val.iloc[0]) if not val.empty else 0.0
            else:
                price_val = 0.0

            cat_price_map[c] = price_val
            category_rows.append({"category": c, "price": price_val})

        # اگر وزن‌هرمتر داریم → قیمت هر متر برای نمایش
        if weight_per_meter_col and weight_per_meter_col in df.columns:
            computed_rows = []
            for r in rows:
                cat = str(r.get(category_col, "") or "").strip()
                price_per_kg = cat_price_map.get(cat, 0.0)

                weight_per_meter = r.get(weight_per_meter_col) or 0.0
                try:
                    weight_per_meter = float(weight_per_meter)
                except (TypeError, ValueError):
                    weight_per_meter = 0.0

                price_per_meter = weight_per_meter * price_per_kg
                r2 = dict(r)
                r2["price_per_meter"] = price_per_meter
                computed_rows.append(r2)
        else:
            # مثل ورق: فقط قیمت کیلو بر اساس دسته نمایش می‌دهیم
            computed_rows = rows

    # حالت عملیات با وزن + قیمت هر کیلو (اکسترود / ریخته‌گری / کششی)
    elif operation_mode and op_wage_col:
        # مقدار فعلی قیمت هر کیلو از دیتافریم (اگر موجود باشد)
        if global_price_col in df.columns:
            series = df[global_price_col].dropna()
            if not series.empty:
                try:
                    global_price_value = float(series.iloc[0])
                except (TypeError, ValueError):
                    global_price_value = 0.0

        computed_rows = []
        for r in rows:
            # وزن
            w = r.get(op_weight_col, 0.0)
            try:
                w = float(w)
            except (TypeError, ValueError):
                w = 0.0

            # اجرت (عدد ثابت برای هر قطعه)
            wage = r.get(op_wage_col, 0.0)
            try:
                wage = float(wage)
            except (TypeError, ValueError):
                wage = 0.0

            # ✅ فرمول درست:
            # هزینه ماده اولیه = وزن × قیمت هر کیلو
            # قیمت کل = هزینه ماده اولیه + اجرت
            material_cost = w * global_price_value
            total_price = material_cost + wage

            r2 = dict(r)
            r2["material_cost"] = material_cost
            r2["total_price"] = total_price
            computed_rows.append(r2)

    # سایر حالت‌ها: همان rows خام

    return render_template(
        "admin/edit.html",
        key=key,
        meta=meta,
        rows=computed_rows,
        category_rows=category_rows,
        pricing_mode=pricing_mode or "per_row",
        category_col=category_col,
        weight_col=weight_per_meter_col,  # برای حالت پروفیل/لوله
        main_price_col=main_price_col,
        message=message,
        # متغیرهای مخصوص عملیات
        operation_mode=operation_mode,
        op_weight_col=op_weight_col,
        op_wage_col=op_wage_col,
        global_price_col=global_price_col,
        global_price_value=global_price_value,
    )


# ----------------------------------------
#  لیست بک‌آپ‌ها  =>  GET /admin/backups/<key>
# ----------------------------------------
@admin_bp.route("/backups/<key>")
def admin_backups(key):
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    if key not in FILES:
        return "کلید نامعتبر.", 404

    backups = list_backups_for_key(key)
    filename = FILES[key]["filename"]
    prefix = os.path.splitext(filename)[0]

    backup_info = []
    for f in backups:
        try:
            ts = f.replace(prefix + "_", "").replace(".xlsx", "")
            dt = datetime.strptime(ts, "%Y%m%d_%H%M%S")
            label = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            label = f
        backup_info.append({"file": f, "label": label})

    msg = None if backups else "⚠️ هیچ فایل بک‌آپی یافت نشد."

    return render_template(
        "admin/backups.html",
        key=key,
        backups=backup_info,
        message=msg,
    )


# ----------------------------------------
#  بازگردانی بک‌آپ  =>  POST /admin/restore/<key>/<backup_name>
# ----------------------------------------
@admin_bp.route("/restore/<key>/<backup_name>", methods=["POST"])
def admin_restore(key, backup_name):
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    try:
        restore_from_backup(key, backup_name, session.get("user", "system"))
        flash("✅ نسخه‌ی بک‌آپ با موفقیت بازگردانی شد.", "success")
    except Exception as e:
        flash(f"❌ خطا در بازگردانی بک‌آپ: {e}", "danger")

    return redirect(url_for("admin.admin_backups", key=key))


# ----------------------------------------
#  نمایش لاگ کامل  => GET /admin/logs
# ----------------------------------------
@admin_bp.route("/logs")
def admin_logs():
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    logs = []
    if os.path.exists(LOG_FILE):
        try:
            df = pd.read_csv(LOG_FILE)
            logs = df.to_dict(orient="records")
        except Exception as e:
            logs = [
                {
                    "datetime": "—",
                    "user": "—",
                    "section": "—",
                    "file": "—",
                    "item_key": "",
                    "item_name": "",
                    "field": "",
                    "old_value": "",
                    "new_value": "",
                    "error": f"⚠️ خطا در خواندن لاگ: {e}",
                }
            ]

    return render_template("admin/logs.html", logs=logs)


# ----------------------------------------
#  جستجوی پیشرفته بین همه اکسل‌ها  =>  GET /admin/search?q=...
# ----------------------------------------
@admin_bp.route("/search")
def admin_search():
    redirect_resp = require_admin()
    if redirect_resp:
        return redirect_resp

    query = request.args.get("q", "").strip()
    results_by_key = {}

    if query:
        q_norm = _normalize_search_text(query)
        if not q_norm:
            return render_template(
                "admin/search.html",
                query=query,
                results_by_key={},
            )
        for key, meta in FILES.items():
            try:
                df, _meta = load_table(key)
            except Exception:
                continue

            if df is None or df.empty:
                continue

            mask = pd.Series(False, index=df.index, dtype=bool)
            for col in df.columns:
                try:
                    col_vals = (
                        df[col]
                        .astype(str)
                        .str.lower()
                        .str.translate(_SEARCH_TRANSLATION)
                        .str.replace(r"[^0-9a-z\u0600-\u06FF]+", "", regex=True)
                        .str.contains(q_norm, na=False, regex=False)
                    )
                    mask |= col_vals
                except Exception:
                    continue

            if not mask.any():
                continue

            sub = df.loc[mask].copy()

            kcol = meta.get("key_col")
            ncol = meta.get("name_col")
            ccol = meta.get("category_col")

            items = []
            for _, row in sub.iterrows():
                items.append(
                    {
                        "item_key": row.get(kcol, ""),
                        "item_name": row.get(ncol, ""),
                        "category": row.get(ccol, "") if ccol and ccol in sub.columns else "",
                    }
                )

            if items:
                results_by_key[key] = {
                    "meta": meta,
                    "items": items,
                }

    return render_template(
        "admin/search.html",
        query=query,
        results_by_key=results_by_key,
    )
