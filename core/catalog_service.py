# core/catalog_service.py
from typing import Dict, Any, Optional

import pandas as pd

from core.admin_service import FILES, load_table


def search_catalog(query: str, dataset_key: Optional[str] = None, limit_per_dataset: int = 50) -> Dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {}

    q_lower = q.lower()
    results_by_key: Dict[str, Any] = {}

    keys = [dataset_key] if dataset_key and dataset_key in FILES else list(FILES.keys())

    for key in keys:
        meta = FILES.get(key, {})

        try:
            df, _meta = load_table(key)
            if _meta:
                meta = _meta
        except Exception:
            continue

        if df is None or df.empty:
            continue

        # سرچ در همه ستون‌ها
        mask = pd.Series(False, index=df.index, dtype=bool)
        for col in df.columns:
            try:
                col_vals = df[col].astype(str).str.lower().str.contains(q_lower, na=False)
                mask |= col_vals
            except Exception:
                continue

        if not mask.any():
            continue

        sub = df.loc[mask].copy()
        if limit_per_dataset and len(sub) > limit_per_dataset:
            sub = sub.head(limit_per_dataset)

        kcol = meta.get("key_col")
        ncol = meta.get("name_col")
        ccol = meta.get("category_col")

        def _to_str(v):
            if v is None:
                return ""
            try:
                if pd.isna(v):
                    return ""
            except Exception:
                pass
            return str(v).strip()

        items = []
        for _, row in sub.iterrows():
            items.append({
                "dataset_key": key,
                "dataset_label": meta.get("label", key),
                "item_key": _to_str(row.get(kcol)) if kcol else "",
                "item_name": _to_str(row.get(ncol)) if ncol else "",
                "category": _to_str(row.get(ccol)) if ccol and ccol in sub.columns else "",
            })

        if items:
            results_by_key[key] = {
                "meta": {
                    "label": meta.get("label", key),
                    "filename": meta.get("filename", ""),
                    "section": meta.get("section", ""),
                    "price_cols": meta.get("price_cols", []) or [],
                    "pricing_mode": meta.get("pricing_mode", "per_row"),
                },
                "items": items,
            }

    return results_by_key
