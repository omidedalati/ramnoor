# core/custom_product_state.py
# -*- coding: utf-8 -*-
"""
⚠️ Legacy JSON state (COMPAT / MIGRATION ONLY)

قبلاً state محصول سفارشی (رینگ/ورق و ...) روی دیسک به صورت JSON نگه‌داری می‌شد.
اکنون منبع اصلی DB است؛ این فایل فقط برای مهاجرت/سازگاری نگه داشته می‌شود:

- فقط READ از فایل‌های قدیمی برای import یک‌باره به DB
- هیچ منطق جدیدی نباید اینجا state را save کند (به‌جز ابزارهای مهاجرت)

✅ نکته: مفهوم «رینگ» دیگر state جداگانه ندارد؛ ورق‌کاری‌ها/لیزر/… همگی Line هستند.
پس این فایل فقط دادهٔ قدیمی را به یک payload خام تبدیل می‌کند تا سرویس مهاجرت تصمیم بگیرد
چطور آن را به CustomProduct / CustomProductLine در DB تبدیل کند.
"""
from __future__ import annotations

import os
import json
from datetime import datetime
from typing import Any, Dict, Optional, Tuple, List

from core.common import now_utc_plus_0330

# =========================================================
# Paths (legacy state storage)
# =========================================================
_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_DATA_DIR = os.path.join(_ROOT_DIR, "data")
_LEGACY_DIR = os.path.join(_DATA_DIR, "product", "custom_products")


def _product_state_path(product_id: str) -> str:
    pid = (product_id or "").strip() or "default"
    safe = "".join(ch for ch in pid if ch.isalnum() or ch in ("-", "_"))
    if not safe:
        safe = "default"
    return os.path.join(_LEGACY_DIR, f"{safe}.json")


# =========================================================
# Public API (compat)
# =========================================================
def legacy_state_exists(product_id: str) -> bool:
    """آیا برای این product_id فایل JSON قدیمی وجود دارد؟"""
    try:
        return os.path.exists(_product_state_path(product_id))
    except Exception:
        return False


def load_legacy_state(product_id: str) -> Dict[str, Any]:
    """
    فقط برای مهاجرت:
    فایل JSON قدیمی را می‌خواند و خروجی خام می‌دهد.
    اگر فایل نبود/خراب بود، {} برمی‌گرداند.
    """
    path = _product_state_path(product_id)
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def parse_legacy_sheet_work_items(legacy_state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    استخراج حداقلی داده‌های ورق‌کاری/رینگ از state قبلی.

    ورودی‌های احتمالی در نسخه قبلی:
      - ring_sheet_item_key
      - rings: [{outer_d_mm, inner_d_mm, thickness_mm, qty_sets, lifts, chain_mode, ...}, ...]

    خروجی:
      لیستی از آیتم‌های ورق‌کاری «خام» برای سرویس مهاجرت.
      thickness_mm فقط hint است (در نسخه جدید ضخامت ورق ورودی کاربر است).
    """
    if not isinstance(legacy_state, dict):
        return []

    rings = legacy_state.get("rings")
    if not isinstance(rings, list):
        return []

    out: List[Dict[str, Any]] = []
    for idx, r in enumerate(rings):
        if not isinstance(r, dict):
            continue

        out.append({
            "legacy_kind": "ring",
            "legacy_line_id": str(r.get("line_id") or f"LEGACY_RING_{idx+1}"),
            "outer_d_mm": r.get("outer_d_mm"),
            "inner_d_mm": r.get("inner_d_mm"),
            "qty": r.get("qty_sets") or r.get("qty") or 1,
            "lifts": r.get("lifts"),
            "chain_mode": r.get("chain_mode"),
            "thickness_mm_hint": r.get("thickness_mm"),
            "sheet_item_key_hint": legacy_state.get("ring_sheet_item_key") or "",
            "raw": r,
        })

    return out


def mark_legacy_state_migrated(product_id: str) -> Tuple[bool, Optional[str]]:
    """
    بعد از مهاجرت موفق، فایل را حذف نمی‌کنیم؛ rename می‌کنیم برای جلوگیری از دوباره‌کاری
    و برای امکان ردیابی.
    """
    src = _product_state_path(product_id)
    if not os.path.exists(src):
        return True, None

    try:
        ts = now_utc_plus_0330().strftime("%Y%m%d_%H%M%S")
        dst = src + f".migrated_{ts}"
        os.replace(src, dst)
        return True, None
    except Exception as e:
        return False, str(e)


# =========================================================
# Disabled legacy save API (guard)
# =========================================================
def _save_state(*args: Any, **kwargs: Any) -> None:
    """❌ عمداً غیر فعال: از این به بعد state باید در DB ذخیره شود."""
    raise RuntimeError("legacy_state_save_disabled_use_db")


def _load_state(product_id: str) -> Dict[str, Any]:
    """
    برای سازگاری با importهای قدیمی:
    این تابع دیگر state رسمی برنمی‌گرداند؛ فقط legacy را می‌خواند.
    """
    return load_legacy_state(product_id)
