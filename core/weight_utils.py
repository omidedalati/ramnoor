# ============================================
# weight_utils.py — ماژول محاسبه وزن قطعات فلزی
# ============================================

import math
import pandas as pd

# --------------------------------------------
# پارامترهای عمومی
# --------------------------------------------
RHO = 8000     # چگالی تقریبی استیل (kg/m3)
CORR = 1.014   # ضریب تجربی تصحیح (برای ضخامت و وزن واقعی)


# =========================================================
# 📘 تابع اصلی: محاسبه وزن یک ردیف
# =========================================================
def calc_weight(row):
    """
    محاسبه وزن برای یک قطعه از BOM بر اساس نوع و ابعاد.
    نوع‌ها:
      - pipe     → لوله
      - plate    → پلیت یا ورق
      - triangle → لچکی
      - box      → قوطی
    """
    typ = str(row.get("نوع", "")).strip().lower()
    count = float(row.get("تعداد", 1) or 1)

    try:
        # -------------------------
        # لوله (Pipe)
        # -------------------------
        if typ == "pipe":
            Do_mm = float(row.get("ضخامت خارجی", 0))   # قطر بیرونی
            x_mm  = float(row.get("ضخامت داخلی", 0))   # ضخامت جداره یا قطر داخلی
            L_mm  = float(row.get("طول", 0))            # طول (mm)

            if Do_mm <= 0 or x_mm <= 0 or L_mm <= 0:
                return None

            # اگر x ضخامت باشد (Do - 2x > 0)
            if (Do_mm - 2 * x_mm) > 0:
                Di_mm = Do_mm - 2 * x_mm
            else:
                Di_mm = x_mm  # در غیر این صورت x قطر داخلی است

            Do, Di, L = Do_mm / 1000, Di_mm / 1000, L_mm / 1000
            V = (math.pi / 4) * (Do ** 2 - Di ** 2) * L

        # -------------------------
        # ورق (Plate)
        # -------------------------
        elif typ == "plate":
            L = float(row.get("طول", 0)) / 1000
            W = float(row.get("عرض", 0)) / 1000
            T = float(row.get("ضخامت", 0)) / 1000
            if L <= 0 or W <= 0 or T <= 0:
                return None
            V = L * W * T

        # -------------------------
        # لچکی (Triangle)
        # -------------------------
        elif typ == "triangle":
            B = float(row.get("مقطع", 0)) / 1000
            H = float(row.get("ارتفاع", 0)) / 1000
            T = float(row.get("ضخامت", 0)) / 1000
            if B <= 0 or H <= 0 or T <= 0:
                return None
            V = 0.5 * B * H * T

        # -------------------------
        # قوطی (Box)
        # -------------------------
        elif typ == "box":
            H = float(row.get("ارتفاع", 0)) / 1000
            L = float(row.get("طول", 0)) / 1000
            W = float(row.get("عرض", 0)) / 1000
            T = float(row.get("ضخامت", 0)) / 1000
            if H <= 0 or L <= 0 or W <= 0 or T <= 0:
                return None
            A_outer = L * W
            A_inner = max((L - 2 * T), 0) * max((W - 2 * T), 0)
            if A_inner <= 0:
                return None
            V = (A_outer - A_inner) * H

        else:
            return None

        # -------------------------
        # محاسبه نهایی وزن
        # -------------------------
        weight_single = V * RHO * CORR
        total_weight = weight_single * count
        return round(total_weight, 3 if typ == "box" else 1)

    except Exception:
        return None


# =========================================================
# ⚙️ تابع اعمال تغییرات کاربر روی DataFrame (در حافظه)
# =========================================================
def apply_weight_calculation(df, custom_data):
    """
    df : pandas.DataFrame
        فایل BOM محصول.
    custom_data : list[dict]
        داده‌های شخصی‌سازی‌شده از session
        مثل [{'index': 3, 'نوع': 'pipe', 'طول': 1000, 'ضخامت داخلی': 3, ...}, ...]

    خروجی: DataFrame جدید با ستون مقدار (مقدار جدید برحسب کیلوگرم)
    """

    if not isinstance(df, pd.DataFrame) or not isinstance(custom_data, list):
        return df

    df_result = df.copy()

    for item in custom_data:
        try:
            idx = item.get("index")
            if idx not in df_result.index:
                continue

            # بروزرسانی مقادیر ورودی فقط در حافظه
            for k, v in item.items():
                if k in df_result.columns:
                    df_result.at[idx, k] = v

            # محاسبه وزن جدید
            w = calc_weight(df_result.loc[idx])
            if w is not None:
                df_result.at[idx, "مقدار"] = w

        except Exception as e:
            print(f"⚠️ خطا در اعمال شخصی‌سازی ردیف {item}: {e}")

    return df_result


# =========================================================
# 🧪 تست سریع (در صورت اجرای مستقیم)
# =========================================================
if __name__ == "__main__":
    test_data = [
        {"نوع": "pipe", "ضخامت خارجی": 140, "ضخامت داخلی": 4, "طول": 1000, "تعداد": 1},
        {"نوع": "plate", "طول": 1000, "عرض": 500, "ضخامت": 10, "تعداد": 2},
        {"نوع": "triangle", "مقطع": 200, "ارتفاع": 300, "ضخامت": 8, "تعداد": 1},
        {"نوع": "box", "طول": 80, "عرض": 40, "ارتفاع": 1000, "ضخامت": 3, "تعداد": 1},
    ]

    df = pd.DataFrame(test_data)
    df["مقدار"] = df.apply(calc_weight, axis=1)
    print(df)
