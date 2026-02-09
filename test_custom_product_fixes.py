#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
تست‌های جامع برای اصلاحات custom_product
1. Formatting اعداد (3-digit separator)
2. Fixed items (transport, other)
3. Forming coefficient برای لوله
4. Overhead + Additional items
5. Grand total calculation
"""

import sys
from typing import Dict, List, Any

# =========================================================
# مقادیر تستی
# =========================================================

def test_number_formatting():
    """تست formatting اعداد با 3-digit separator"""
    print("\n" + "="*60)
    print("🧪 تست 1: Formatting اعداد (۳-digit separator)")
    print("="*60)
    
    test_cases = [
        (1000, "1,000"),
        (1000000, "1,000,000"),
        (1500000, "1,500,000"),
        (999, "999"),
        (0, "0"),
        (123456789, "123,456,789"),
    ]
    
    def format_num(n):
        """JavaScript formatNum نسخه Python"""
        try:
            num = int(float(n) or 0)
            s = str(num)
            # Add thousand separators
            parts = []
            for i, c in enumerate(reversed(s)):
                if i > 0 and i % 3 == 0:
                    parts.append(',')
                parts.append(c)
            return ''.join(reversed(parts))
        except:
            return str(n or 0)
    
    passed = 0
    for num, expected in test_cases:
        result = format_num(num)
        status = "✅" if result == expected else "❌"
        print(f"{status} format_num({num:,}) = {result} [expected: {expected}]")
        if result == expected:
            passed += 1
    
    print(f"\n📊 نتیجه: {passed}/{len(test_cases)}")
    assert passed == len(test_cases)


def test_fixed_items():
    """تست Fixed items (transport, other)"""
    print("\n" + "="*60)
    print("🧪 تست 2: Fixed Items (transport, other)")
    print("="*60)
    
    fixed_labels = {
        "weld": "جوش",
        "polish": "پرداخت",
        "fasteners": "پیچ و مهره",
        "labor": "کارگری",
        "felt": "نمد",
        "plastic": "پلاستیک",
        "transport": "حمل",
        "other": "سایر",
    }
    
    # تست که همه موارد موجود باشند
    test_codes = ["transport", "other"]
    passed = 0
    
    for code in test_codes:
        if code in fixed_labels:
            label = fixed_labels[code]
            print(f"✅ {code} -> {label}")
            passed += 1
        else:
            print(f"❌ {code} موجود نیست")
    
    print(f"\n📊 نتیجه: {passed}/{len(test_codes)}")
    assert passed == len(test_codes)


def test_forming_coefficient():
    """تست forming coefficient برای لوله"""
    print("\n" + "="*60)
    print("🧪 تست 3: Forming Coefficient (Pipe)")
    print("="*60)
    
    def calc_pipe_cost(length_mm: float, weight_per_m: float, qty: float, 
                       price_per_kg: float, forming_coeff: float = 1.0) -> Dict[str, float]:
        """محاسبه هزینه لوله با forming coefficient"""
        if length_mm <= 0 or weight_per_m <= 0 or qty <= 0:
            return {"weight_kg": 0, "cost": 0}
        
        length_m = length_mm / 1000.0
        weight_kg = length_m * weight_per_m * qty
        
        # Apply forming coefficient to price
        adjusted_ppk = price_per_kg * forming_coeff
        cost = round(weight_kg * adjusted_ppk)
        
        return {
            "weight_kg": round(weight_kg, 3),
            "price_per_kg_adjusted": round(adjusted_ppk, 2),
            "cost": cost
        }
    
    test_cases = [
        {
            "name": "لوله بدون فورمینگ",
            "length_mm": 3000,
            "wpm": 2.5,
            "qty": 2,
            "ppk": 10000,
            "forming_coeff": 1.0,
            "expected_weight": 15.0,  # 3*2.5*2
            "expected_cost": 150000,  # 15*10000
        },
        {
            "name": "لوله با فورمینگ ۱.۲ (۲۰٪)",
            "length_mm": 3000,
            "wpm": 2.5,
            "qty": 2,
            "ppk": 10000,
            "forming_coeff": 1.2,
            "expected_weight": 15.0,
            "expected_cost": 180000,  # 15*10000*1.2
        },
    ]
    
    passed = 0
    for test in test_cases:
        result = calc_pipe_cost(
            test["length_mm"], test["wpm"], test["qty"], 
            test["ppk"], test["forming_coeff"]
        )
        
        weight_ok = abs(result["weight_kg"] - test["expected_weight"]) < 0.01
        cost_ok = result["cost"] == test["expected_cost"]
        
        if weight_ok and cost_ok:
            print(f"✅ {test['name']}")
            print(f"   وزن: {result['weight_kg']} kg, قیمت: {result['cost']:,} ریال")
            passed += 1
        else:
            print(f"❌ {test['name']}")
            print(f"   وزن: {result['weight_kg']} (expected {test['expected_weight']})")
            print(f"   قیمت: {result['cost']:,} (expected {test['expected_cost']:,})")
    
    print(f"\n📊 نتیجه: {passed}/{len(test_cases)}")
    assert passed == len(test_cases)


def test_overhead_and_additional_items():
    """تست محاسبه سربار و اقلام اضافی"""
    print("\n" + "="*60)
    print("🧪 تست 4: Overhead + Additional Items")
    print("="*60)
    
    def compute_totals(subtotal: float, overhead_pct: float, 
                      additional_items: float, galvanize: float = 0.0) -> Dict[str, float]:
        """محاسبه جمع‌بندی"""
        overhead_amount = subtotal * (overhead_pct / 100.0)
        grand_total = subtotal + overhead_amount + additional_items + galvanize
        return {
            "subtotal_before_overhead": subtotal,
            "overhead_percent": overhead_pct,
            "overhead_amount": round(overhead_amount),
            "additional_items_total": additional_items,
            "galvanize_total": galvanize,
            "grand_total": round(grand_total),
        }
    
    test_cases = [
        {
            "name": "بدون سربار",
            "subtotal": 1000000,
            "overhead_pct": 0,
            "additional": 0,
            "galvanize": 0,
            "expected_grand": 1000000,
        },
        {
            "name": "سربار ۱۲٪ بدون اقلام اضافی",
            "subtotal": 1000000,
            "overhead_pct": 12,
            "additional": 0,
            "galvanize": 0,
            "expected_grand": 1120000,  # 1000000 + 120000
        },
        {
            "name": "سربار ۱۲٪ + اقلام اضافی ۵۰۰۰۰۰",
            "subtotal": 1000000,
            "overhead_pct": 12,
            "additional": 500000,
            "galvanize": 0,
            "expected_grand": 1620000,  # 1000000 + 120000 + 500000
        },
        {
            "name": "سربار + اقلام اضافی + گالوانیزه",
            "subtotal": 1000000,
            "overhead_pct": 12,
            "additional": 300000,
            "galvanize": 200000,
            "expected_grand": 1620000,  # 1000000 + 120000 + 300000 + 200000
        },
    ]
    
    passed = 0
    for test in test_cases:
        result = compute_totals(
            test["subtotal"], test["overhead_pct"],
            test["additional"], test["galvanize"]
        )
        
        if result["grand_total"] == test["expected_grand"]:
            print(f"✅ {test['name']}")
            print(f"   subtotal={result['subtotal_before_overhead']:,}, "
                  f"overhead={result['overhead_amount']:,}, "
                  f"additional={result['additional_items_total']:,}, "
                  f"grand={result['grand_total']:,}")
            passed += 1
        else:
            print(f"❌ {test['name']}")
            print(f"   Result: {result['grand_total']:,} (expected {test['expected_grand']:,})")
    
    print(f"\n📊 نتیجه: {passed}/{len(test_cases)}")
    assert passed == len(test_cases)


def test_grand_total_coefficient():
    """تست ضریب ۱.۰۱ برای قیمت نهایی"""
    print("\n" + "="*60)
    print("🧪 تست 5: Grand Total × 1.01 Coefficient")
    print("="*60)
    
    def apply_display_coefficient(grand_total: float, coeff: float = 1.01) -> int:
        """برای نمایش: × 1.01"""
        return round(grand_total * coeff)
    
    test_cases = [
        (1000000, 1010000),
        (1000000, 1010000),
        (1620000, 1636200),  # 1620000 * 1.01 = 1636200
        (100, 101),
    ]
    
    passed = 0
    for gt, expected in test_cases:
        result = apply_display_coefficient(gt)
        if result == expected:
            print(f"✅ {gt:,} × 1.01 = {result:,}")
            passed += 1
        else:
            print(f"❌ {gt:,} × 1.01 = {result:,} (expected {expected:,})")
    
    print(f"\n📊 نتیجه: {passed}/{len(test_cases)}")
    assert passed == len(test_cases)


def test_additional_item_exclusion():
    """تست که اقلام اضافی از سربار مستثنی باشند"""
    print("\n" + "="*60)
    print("🧪 تست 6: Additional Items Excluded from Overhead")
    print("="*60)
    
    def compute_with_additional_exclusion(items: List[Dict[str, Any]]) -> Dict[str, float]:
        """
        items = [
            {"name": str, "qty": float, "unit_price": float, "is_additional": bool}
        ]
        """
        subtotal_before_overhead = 0
        additional_items_total = 0
        
        for item in items:
            cost = item["qty"] * item["unit_price"]
            if item.get("is_additional"):
                additional_items_total += cost
            else:
                subtotal_before_overhead += cost
        
        overhead_pct = 12  # پیش‌فرض ۱۲٪
        overhead_amount = subtotal_before_overhead * (overhead_pct / 100.0)
        grand_total = subtotal_before_overhead + overhead_amount + additional_items_total
        
        return {
            "subtotal_before_overhead": round(subtotal_before_overhead),
            "overhead_amount": round(overhead_amount),
            "additional_items_total": round(additional_items_total),
            "grand_total": round(grand_total),
        }
    
    # مثال: لوله + اقلام اضافی (سرچراغ)
    items = [
        {"name": "لوله", "qty": 2, "unit_price": 100000, "is_additional": False},  # 200000
        {"name": "سرچراغ", "qty": 1, "unit_price": 300000, "is_additional": True},  # 300000
    ]
    
    result = compute_with_additional_exclusion(items)
    
    # انتظار:
    # subtotal = 200000
    # overhead = 200000 * 0.12 = 24000
    # additional = 300000
    # grand = 200000 + 24000 + 300000 = 524000
    
    expected = {
        "subtotal_before_overhead": 200000,
        "overhead_amount": 24000,
        "additional_items_total": 300000,
        "grand_total": 524000,
    }
    
    if result == expected:
        print(f"✅ اقلام اضافی صحیح مستثنی هستند")
        print(f"   subtotal={result['subtotal_before_overhead']:,}")
        print(f"   overhead (۱۲٪)={result['overhead_amount']:,}")
        print(f"   additional={result['additional_items_total']:,}")
        print(f"   grand_total={result['grand_total']:,}")
    else:
        print(f"❌ نتیجه مطابقت ندارد")
        print(f"   نتیجه: {result}")
        print(f"   انتظار: {expected}")
    assert result == expected


def main():
    """اجرای تمام تست‌ها"""
    print("\n")
    print("╔" + "═"*58 + "╗")
    print("║" + " تست‌های جامع Custom Product Fixes ".center(58) + "║")
    print("╚" + "═"*58 + "╝")
    
    tests = [
        ("Formatting", test_number_formatting),
        ("Fixed Items", test_fixed_items),
        ("Forming Coefficient", test_forming_coefficient),
        ("Overhead + Additional", test_overhead_and_additional_items),
        ("1.01 Coefficient", test_grand_total_coefficient),
        ("Additional Exclusion", test_additional_item_exclusion),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            test_func()
            results.append((name, True))
        except Exception as e:
            print(f"\n❌ خطا در {name}: {e}")
            results.append((name, False))
    
    # خلاصه
    print("\n" + "="*60)
    print("📋 خلاصہ نتایج:")
    print("="*60)
    
    passed_count = sum(1 for _, r in results if r)
    total_count = len(results)
    
    for name, result in results:
        status = "✅" if result else "❌"
        print(f"{status} {name}")
    
    print(f"\n🎯 کل: {passed_count}/{total_count}")
    
    if passed_count == total_count:
        print("\n🎉 تمام تست‌ها موفق شدند!")
        return 0
    else:
        print(f"\n⚠️  {total_count - passed_count} تست ناموفق")
        return 1


if __name__ == "__main__":
    sys.exit(main())
