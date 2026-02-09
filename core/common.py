# core/common.py
# -*- coding: utf-8 -*-
# Helpers عمومی و بی‌وابستگی (بدون Flask/Blueprint/side effects)
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional


_NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")


# ------------------------------
# Time helpers (timezone-aware)
# ------------------------------
# Project-wide preferred timezone: UTC+03:30
TZ_UTC_PLUS_0330 = timezone(timedelta(hours=3, minutes=30))


def now_utc_plus_0330() -> datetime:
    """Timezone-aware 'now' in UTC+03:30."""
    return datetime.now(TZ_UTC_PLUS_0330)


def is_blank(v: Any) -> bool:
    """
    خالی/نامعتبر بودن مقدار را تشخیص می‌دهد.
    - None
    - NaN (float)
    - رشته خالی یا "nan/none/null" (case-insensitive)
    """
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    s = str(v).strip()
    return (s == "") or (s.lower() in ("nan", "none", "null"))


def to_str(v: Any) -> str:
    """تبدیل امن به رشته (trim)؛ اگر blank باشد رشته خالی."""
    return "" if is_blank(v) else str(v).strip()


def to_float(v: Any, default: Optional[float] = None) -> Optional[float]:
    """تبدیل امن به float؛ اگر blank/نامعتبر باشد default."""
    if is_blank(v):
        return default
    try:
        return float(str(v).strip())
    except Exception:
        return default


def round_f(x: Optional[float], nd: int) -> Optional[float]:
    """round امن برای float؛ اگر None باشد None."""
    if x is None:
        return None
    try:
        return round(float(x), nd)
    except Exception:
        return None


def normalize_item_key(v: Any) -> str:
    """
    نرمال‌سازی کلیدهای اکسل:
      - "20004003" == "20004003.0" == "20004003.00" -> "20004003"
      - اگر اعشار معنی‌دار باشد (مثلاً "12.34") همان (بدون صفرهای انتهایی) برمی‌گردد.
      - رشته‌های غیرعددی: فقط trim.
    نکته: اگر کلیدهای شما «صفر پیشرو» داشته باشند و اکسل آن را عددی ذخیره کرده باشد،
    آن صفرها از ابتدا از بین رفته و قابل بازیابی نیست.
    """
    s = to_str(v).strip()
    if not s:
        return ""

    if _NUM_RE.match(s):
        try:
            d = Decimal(s)
        except (InvalidOperation, ValueError):
            return s

        if d == d.to_integral_value():
            return str(d.to_integral_value())

        txt = format(d.normalize(), "f")
        txt = txt.rstrip("0").rstrip(".")
        return txt

    return s


# ------------------------------
# Jalali (Shamsi) date helper
# ------------------------------

def to_jalali_str(dt: Any, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """Convert a datetime to Jalali (Shamsi) string if jdatetime is available.

    If jdatetime is not installed, return Gregorian string formatted with fmt.
    Accepts datetime.datetime or date-like objects.
    """
    if not dt:
        return "—"
    try:
        import jdatetime
        # jdatetime supports datetime.fromgregorian
        try:
            jdt = jdatetime.datetime.fromgregorian(datetime=dt)
            return jdt.strftime(fmt)
        except Exception:
            try:
                jdate = jdatetime.date.fromgregorian(date=dt)
                return jdate.strftime(fmt.split(' ')[0])
            except Exception:
                pass
    except Exception:
        pass

    # Fallback to strftime
    try:
        return dt.strftime(fmt)
    except Exception:
        try:
            return str(dt)
        except Exception:
            return "—"
