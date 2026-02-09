# core/keys.py
# -*- coding: utf-8 -*-
# نرمال‌سازی و مقایسه کلیدهای آیتم (حل مشکل 20004003 vs 20004003.0)
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from core.common import to_str


_NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")


def norm_item_key(v: Any) -> str:
    """
    نرمال‌سازی کلید:
      - "20004003" == "20004003.0" == "20004003.00" -> "20004003"
      - اگر اعشار معنی‌دار باشد (مثلاً "12.34") همان (بدون صفرهای انتهایی) برمی‌گردد.
      - رشته‌های غیرعددی دست‌نخورده می‌مانند (فقط trim).
    """
    s = to_str(v).strip()
    if not s:
        return ""

    # اگر رشته ظاهراً عددی است، با Decimal نرمال‌سازی می‌کنیم (بدون خطای float)
    if _NUM_RE.match(s):
        try:
            d = Decimal(s)
        except (InvalidOperation, ValueError):
            return s

        # اگر عدد صحیح است: 20004003.0 -> 20004003
        if d == d.to_integral_value():
            # توجه: اگر کاربر کلیدهای با صفر پیشرو داشته باشد،
            # معمولاً از اکسل به صورت عددی می‌آید و آن صفرها از ابتدا از دست رفته‌اند.
            return str(d.to_integral_value())

        # اعشار معنی‌دار: صفرهای انتهایی را حذف می‌کنیم
        txt = format(d.normalize(), "f")
        txt = txt.rstrip("0").rstrip(".")
        return txt

    return s


def keys_equivalent(a: Any, b: Any) -> bool:
    """
    مقایسه مقاوم کلیدها:
      "20004003" == "20004003.0" => True
      برای کلیدهای غیرعددی: مقایسه‌ی رشته‌ای (case-insensitive).
    """
    na = norm_item_key(a)
    nb = norm_item_key(b)

    if not na or not nb:
        return False

    if na == nb:
        return True

    # اگر هر دو عددی‌اند، با Decimal مقایسه می‌کنیم
    if _NUM_RE.match(na) and _NUM_RE.match(nb):
        try:
            return Decimal(na) == Decimal(nb)
        except (InvalidOperation, ValueError):
            return False

    # غیرعددی: مقایسه بدون حساسیت به حروف
    return na.strip().lower() == nb.strip().lower()
