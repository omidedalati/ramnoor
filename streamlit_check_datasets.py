import traceback
from typing import Any, Dict, Tuple

import pandas as pd
import streamlit as st

# تلاش برای ایمپورت از پروژه فعلی
# اگر پروژه‌ت ساختار متفاوت داره، مسیر ایمپورت رو اصلاح کن
from core.admin_service import FILES, load_table


st.set_page_config(
    page_title="Dataset Loader Checker",
    layout="wide",
)

st.title("✅ تست خواندن دیتاست‌ها (مثل ادمین)")
st.caption("این ابزار با FILES و load_table همه دیتاست‌ها را می‌خواند و وضعیت هرکدام را نشان می‌دهد.")

# ---------- Helpers ----------
def safe_str(x):
    return "" if x is None else str(x)

@st.cache_data(show_spinner=False)
def try_load(key: str) -> Dict[str, Any]:
    """
    خروجی استاندارد برای هر دیتاست:
    {
        ok: bool,
        key: str,
        meta: dict,
        rows: int,
        cols: int,
        columns: list,
        head: DataFrame,
        error: str,
        traceback: str
    }
    """
    meta = FILES.get(key, {}) or {}
    out = {
        "ok": False,
        "key": key,
        "meta": meta,
        "rows": 0,
        "cols": 0,
        "columns": [],
        "head": pd.DataFrame(),
        "error": "",
        "traceback": "",
    }

    try:
        df, meta_loaded = load_table(key)

        if isinstance(meta_loaded, dict):
            meta = {**meta, **meta_loaded}
            out["meta"] = meta

        if df is None:
            out["ok"] = True
            return out

        if not isinstance(df, pd.DataFrame):
            out["error"] = f"load_table خروجی DataFrame نداد. type={type(df)}"
            return out

        out["ok"] = True
        out["rows"] = int(len(df))
        out["cols"] = int(len(df.columns))
        out["columns"] = list(df.columns)
        out["head"] = df.head(50).copy()

        return out

    except Exception as e:
        out["error"] = safe_str(e)
        out["traceback"] = traceback.format_exc()
        return out


# ---------- Sidebar controls ----------
all_keys = sorted(list(FILES.keys()))
st.sidebar.header("کنترل‌ها")

filter_text = st.sidebar.text_input("فیلتر بر اساس key/label/filename", "")
show_only_errors = st.sidebar.checkbox("فقط خطادارها", value=False)
auto_preview_first_error = st.sidebar.checkbox("بعد از لود، اولین خطا را باز کن", value=True)

# ---------- Build status table ----------
records = []
loaded_cache = {}

for key in all_keys:
    meta = FILES.get(key, {}) or {}
    label = meta.get("label") or key
    filename = meta.get("filename", "")
    section = meta.get("section", "")
    key_col = meta.get("key_col", "")
    name_col = meta.get("name_col", "")

    # فیلتر متنی ساده روی متادیتا
    hay = " ".join([key, safe_str(label), safe_str(filename), safe_str(section)]).lower()
    if filter_text.strip():
        if filter_text.strip().lower() not in hay:
            continue

    info = try_load(key)
    loaded_cache[key] = info

    if show_only_errors and info["ok"]:
        continue

    records.append({
        "key": key,
        "label": label,
        "section": section,
        "filename": filename,
        "key_col(meta)": key_col,
        "name_col(meta)": name_col,
        "ok": info["ok"],
        "rows": info["rows"],
        "cols": info["cols"],
        "error": info["error"],
    })

status_df = pd.DataFrame(records)

# ---------- Summary ----------
col1, col2, col3, col4 = st.columns(4)

total_visible = len(status_df)
total_all = len(all_keys)
ok_count = int(status_df["ok"].sum()) if total_visible else 0
err_count = total_visible - ok_count

col1.metric("کل دیتاست‌ها", total_all)
col2.metric("نمایش فعلی", total_visible)
col3.metric("موفق", ok_count)
col4.metric("خطادار", err_count)

st.divider()

# ---------- Status table ----------
st.subheader("وضعیت خواندن دیتاست‌ها")
if status_df.empty:
    st.info("هیچ دیتاستی مطابق فیلتر فعلی پیدا نشد.")
else:
    st.dataframe(status_df, use_container_width=True, hide_index=True)

st.divider()

# ---------- Detailed viewer ----------
st.subheader("جزئیات هر دیتاست")

# انتخاب دیتاست برای بررسی دستی
keys_for_select = list(status_df["key"].unique()) if not status_df.empty else all_keys
selected_key = st.selectbox("انتخاب دیتاست برای نمایش جزئیات", options=keys_for_select)

if selected_key:
    info = loaded_cache.get(selected_key) or try_load(selected_key)

    meta = info.get("meta", {}) or {}

    c1, c2, c3 = st.columns([1.2, 1.2, 2])

    with c1:
        st.markdown("### Meta")
        st.write({
            "key": selected_key,
            "label": meta.get("label") or selected_key,
            "section": meta.get("section", ""),
            "filename": meta.get("filename", ""),
            "pricing_mode": meta.get("pricing_mode", ""),
            "price_cols": meta.get("price_cols", []),
            "category_col": meta.get("category_col", ""),
            "key_col": meta.get("key_col", ""),
            "name_col": meta.get("name_col", ""),
        })

    with c2:
        st.markdown("### Stats")
        st.write({
            "ok": info["ok"],
            "rows": info["rows"],
            "cols": info["cols"],
        })

    with c3:
        st.markdown("### Columns")
        st.write(info.get("columns", []))

    if not info["ok"]:
        st.error("❌ خطا در خواندن دیتاست")
        st.code(info.get("error", ""))
        tb = info.get("traceback")
        if tb:
            with st.expander("نمایش traceback"):
                st.code(tb)
    else:
        st.success("✅ دیتاست با موفقیت خوانده شد.")
        head_df = info.get("head", pd.DataFrame())
        if head_df is None or head_df.empty:
            st.warning("دیتاست خالی است یا نمونه‌ای برای نمایش ندارد.")
        else:
            st.markdown("### نمونه 50 ردیف اول")
            st.dataframe(head_df, use_container_width=True)

st.divider()

# ---------- Auto expand first error ----------
if auto_preview_first_error and not status_df.empty:
    err_rows = status_df[status_df["ok"] == False]
    if len(err_rows) > 0:
        first_err_key = err_rows.iloc[0]["key"]
        with st.expander(f"اولین دیتاست خطادار: {first_err_key}", expanded=False):
            info = loaded_cache.get(first_err_key) or try_load(first_err_key)
            st.code(info.get("error", ""))
            tb = info.get("traceback")
            if tb:
                st.code(tb)
