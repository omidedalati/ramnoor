# core/ready_product_service.py
# -*- coding: utf-8 -*-
"""
سرویس محصولات آماده (کاور، سایر، ...)
این محصولات در فولدرهای دسته‌بندی ذخیره شده‌اند
"""
from __future__ import annotations

import os
import json
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(ROOT_DIR, "data")
PRODUCT_DIR = os.path.join(DATA_DIR, "product")

CATEGORY_GROUPS = {
    "pole": {"folder": "پایه چراغ", "label": "پایه چراغ"},
    "head": {"folder": "سرچراغ", "label": "سرچراغ"},
    "cover": {"folder": "کاور", "label": "کاور"},
    "other": {"folder": "سایر", "label": "سایر"},
}


def _find_category_folder(group_slug: str) -> Optional[str]:
    """
    پیدا کردن مسیر فولدر دسته‌بندی
    """
    if group_slug not in CATEGORY_GROUPS:
        return None

    desired_name = CATEGORY_GROUPS[group_slug].get("folder")
    if not desired_name:
        return None

    if not os.path.isdir(PRODUCT_DIR):
        return None

    try:
        entries = [d for d in os.listdir(PRODUCT_DIR) if os.path.isdir(os.path.join(PRODUCT_DIR, d))]
    except Exception:
        return None

    # جستجوی دقیق
    for d in entries:
        if d == desired_name:
            return os.path.join(PRODUCT_DIR, d)

    # جستجوی فازی
    desired_lower = desired_name.lower()
    for d in entries:
        if d.lower() == desired_lower:
            return os.path.join(PRODUCT_DIR, d)

    return None


def _load_product_metadata(folder_path: str, product_code: str) -> Optional[Dict[str, Any]]:
    """
    بارگذاری فایل metadata.json برای یک محصول
    """
    metadata_file = os.path.join(folder_path, product_code, "metadata.json")
    if not os.path.exists(metadata_file):
        return None

    try:
        with open(metadata_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _load_product_image(folder_path: str, product_code: str) -> Optional[bytes]:
    """
    بارگذاری تصویر اصلی محصول
    """
    product_folder = os.path.join(folder_path, product_code)
    if not os.path.exists(product_folder):
        return None

    for ext in [".jpg", ".jpeg", ".png", ".webp"]:
        img_file = os.path.join(product_folder, f"image{ext}")
        if os.path.exists(img_file):
            try:
                with open(img_file, "rb") as f:
                    return f.read()
            except Exception:
                pass

    return None


def get_ready_products_in_group(group_slug: str) -> List[Dict[str, Any]]:
    """
    دریافت لیست محصولات آماده در یک گروه
    """
    folder_path = _find_category_folder(group_slug)
    if not folder_path or not os.path.exists(folder_path):
        return []

    products = []
    try:
        entries = [d for d in os.listdir(folder_path) if os.path.isdir(os.path.join(folder_path, d))]
    except Exception:
        return []

    for product_code in entries:
        meta = _load_product_metadata(folder_path, product_code)
        if not meta:
            continue

        img_bytes = _load_product_image(folder_path, product_code)

        products.append({
            "code": product_code,
            "name": meta.get("name", product_code),
            "description": meta.get("description", ""),
            "price": meta.get("price", 0.0),
            "unit": meta.get("unit", "عدد"),
            "image_data": img_bytes,
            "metadata": meta,
        })

    return products


def get_ready_product(group_slug: str, product_code: str) -> Optional[Dict[str, Any]]:
    """
    دریافت جزئیات یک محصول آماده
    """
    folder_path = _find_category_folder(group_slug)
    if not folder_path:
        return None

    meta = _load_product_metadata(folder_path, product_code)
    if not meta:
        return None

    img_bytes = _load_product_image(folder_path, product_code)

    return {
        "code": product_code,
        "name": meta.get("name", product_code),
        "description": meta.get("description", ""),
        "price": meta.get("price", 0.0),
        "unit": meta.get("unit", "عدد"),
        "image_data": img_bytes,
        "metadata": meta,
    }
