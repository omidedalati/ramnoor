#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
تست‌های Backend برای compute_pricing
شامل: forming coefficient، overhead، additional items، galvanize
"""

import sys
sys.path.insert(0, 'e:/project_root')

from core.custom_product_pricing import compute_pricing
from core.models import CustomProductSettings


def test_pipe_with_forming():
    """تست لوله با forming coefficient"""
    print("\n" + "="*60)
    print("🧪 Backend تست 1: Pipe با Forming Coefficient")
    print("="*60)
    
    # محاسبات
    settings = CustomProductSettings()
    
    # لوله: 3000mm، 2.5 kg/m، qty=2، price=10000/kg
    # بدون forming: 3*2.5*2 * 10000 = 150000
    # با forming 1.2: 3*2.5*2 * (10000*1.2) = 180000
    
    lines_without_forming = [
        {
            "line_kind": "pipe",
            "line_id": "L1",
            "line_key": "pipe_1",
            "title": "لوله فولاد 50×50",
            "dataset_key": "pipe",
            "item_key": "50x50",
            "length_mm": 3000,
            "weight_per_m": 2.5,
            "price_per_kg": 10000,
            "qty": 2,
            "unit": "m",
        }
    ]
    
    lines_with_forming = [
        {
            "line_kind": "pipe",
            "line_id": "L1",
            "line_key": "pipe_1",
            "title": "لوله فولاد 50×50",
            "dataset_key": "pipe",
            "item_key": "50x50",
            "length_mm": 3000,
            "weight_per_m": 2.5,
            "price_per_kg": 10000,
            "qty": 2,
            "unit": "m",
            "ops": {"forming": True},
            "wages": {"forming": 1.2},
        }
    ]
    
    result_no_form = compute_pricing(
        bom_lines=lines_without_forming,
        settings=settings,
        include_galvanize=False,
        overhead_percent=0
    )
    
    result_with_form = compute_pricing(
        bom_lines=lines_with_forming,
        settings=settings,
        include_galvanize=False,
        overhead_percent=0
    )
    
    grand_no_form = result_no_form["totals"]["grand_total"]
    grand_with_form = result_with_form["totals"]["grand_total"]
    
    print(f"بدون Forming: {grand_no_form:,} ریال")
    print(f"با Forming 1.2: {grand_with_form:,} ریال")
    print(f"تفاوت: {grand_with_form - grand_no_form:,} ریال (۲۰٪)")
    
    # Check: with_form should be about 1.2x of no_form
    ratio = grand_with_form / grand_no_form if grand_no_form > 0 else 0
    print(f"نسبت: {ratio:.2f}x")
    
    assert abs(ratio - 1.2) < 0.01, f"forming ratio mismatch: {ratio:.4f}"


def test_overhead_calculation():
    """تست محاسبه سربار"""
    print("\n" + "="*60)
    print("🧪 Backend تست 2: Overhead Calculation")
    print("="*60)
    
    settings = CustomProductSettings()
    
    # ساده: یک item با 1000000 قیمت
    lines = [
        {
            "line_kind": "item",
            "line_id": "L1",
            "line_key": "item_1",
            "title": "قطعه‌ای",
            "qty": 1,
            "unit_price": 1000000,
        }
    ]
    
    result = compute_pricing(
        bom_lines=lines,
        settings=settings,
        include_galvanize=False,
        overhead_percent=12  # 12% overhead
    )
    
    subtotal = result["totals"]["subtotal_before_overhead"]
    overhead = result["totals"]["overhead_amount"]
    grand = result["totals"]["grand_total"]
    
    print(f"Subtotal: {subtotal:,} ریال")
    print(f"Overhead (12%): {overhead:,} ریال")
    print(f"Grand Total: {grand:,} ریال")
    
    expected_overhead = 1000000 * 0.12
    expected_grand = 1000000 + expected_overhead
    
    assert overhead == round(expected_overhead)
    assert grand == round(expected_grand)


def test_additional_items_excluded_from_overhead():
    """
    تست: اقلام اضافی (additional_item kind) 
    از سربار مستثنی باشند
    """
    print("\n" + "="*60)
    print("🧪 Backend تست 3: Additional Items Excluded")
    print("="*60)
    
    settings = CustomProductSettings()
    
    lines = [
        {
            "line_kind": "item",
            "line_id": "L1",
            "line_key": "item_1",
            "title": "لوله اصلی",
            "qty": 1,
            "unit_price": 1000000,  # subtotal base
        },
        {
            "line_kind": "additional_item",
            "line_id": "L2",
            "line_key": "add_1",
            "title": "سرچراغ (اضافی)",
            "qty": 1,
            "unit_price": 300000,  # excluded from overhead
        }
    ]
    
    result = compute_pricing(
        bom_lines=lines,
        settings=settings,
        include_galvanize=False,
        overhead_percent=12  # 12% overhead
    )
    
    subtotal = result["totals"]["subtotal_before_overhead"]
    additional = result["totals"].get("additional_items_total", 0)  # اگر موجود باشد
    overhead = result["totals"]["overhead_amount"]
    grand = result["totals"]["grand_total"]
    
    print(f"Subtotal (بدون اضافی): {subtotal:,} ریال")
    print(f"Additional Items: {additional:,} ریال")
    print(f"Overhead (12% on subtotal only): {overhead:,} ریال")
    print(f"Grand Total: {grand:,} ریال")
    
    # سربار باید فقط روی subtotal باشد، نه على اضافی
    # expected: 1000000 + (1000000*0.12) + 300000 = 1420000
    expected_overhead = 1000000 * 0.12
    expected_grand = 1000000 + expected_overhead + 300000
    
    assert overhead == round(expected_overhead)
    assert grand == round(expected_grand)


def test_grand_total_includes_all():
    """
    تست: Grand Total شامل همه موارد
    = subtotal + overhead + additional + galvanize
    """
    print("\n" + "="*60)
    print("🧪 Backend تست 4: Grand Total = All Components")
    print("="*60)
    
    settings = CustomProductSettings()
    settings.galvanize_price_per_kg_by_thickness_mm = {
        "2": 1000,
        "3": 1500,
        "4": 2000,
    }
    
    # لوله 4mm (برای galvanize)
    lines = [
        {
            "line_kind": "pipe",
            "line_id": "L1",
            "line_key": "pipe_1",
            "title": "لوله ۴mm",
            "length_mm": 2000,  # 2m
            "weight_per_m": 5.0,  # 5 kg/m
            "price_per_kg": 10000,
            "qty": 1,
            "thickness_mm": 4,  # الگو: 4mm
        },
        {
            "line_kind": "additional_item",
            "line_id": "L2",
            "line_key": "add_1",
            "title": "سرچراغ",
            "qty": 1,
            "unit_price": 200000,
        }
    ]
    
    result = compute_pricing(
        bom_lines=lines,
        settings=settings,
        include_galvanize=True,  # galvanize فعال است
        overhead_percent=10,
    )
    
    subtotal = result["totals"]["subtotal_before_overhead"]
    overhead = result["totals"]["overhead_amount"]
    additional = result["totals"].get("additional_items_total", 0) 
    galvanize = result["totals"]["galvanize_total"]
    grand = result["totals"]["grand_total"]
    
    print(f"Subtotal: {subtotal:,}")
    print(f"Overhead (10%): {overhead:,}")
    print(f"Additional Items: {additional:,}")
    print(f"Galvanize: {galvanize:,}")
    print(f"Grand Total: {grand:,}")
    print()
    
    # محاسبه دستی
    # لوله: 2m * 5kg/m * 1 * 10000 = 100000
    # سربار: 100000 * 0.1 = 10000
    # اضافی: 200000
    # گالوانیزه: 2m * 5kg/m * 1 * 2000 (4mm rate) = 20000
    # کل: 100000 + 10000 + 200000 + 20000 = 330000
    
    expected_subtotal = 100000
    expected_overhead = 10000
    expected_additional = 200000
    expected_galvanize = 20000
    expected_grand = expected_subtotal + expected_overhead + expected_additional + expected_galvanize
    
    subtotal_ok = subtotal == expected_subtotal
    overhead_ok = overhead == expected_overhead
    additional_ok = additional == expected_additional
    galvanize_ok = galvanize == expected_galvanize
    grand_ok = grand == expected_grand
    
    print(f"✓ Subtotal OK: {subtotal_ok} ({subtotal} == {expected_subtotal})")
    print(f"✓ Overhead OK: {overhead_ok} ({overhead} == {expected_overhead})")
    print(f"✓ Additional OK: {additional_ok} ({additional} == {expected_additional})")
    print(f"✓ Galvanize OK: {galvanize_ok} ({galvanize} == {expected_galvanize})")
    print(f"✓ Grand OK: {grand_ok} ({grand} == {expected_grand})")
    
    assert all([subtotal_ok, overhead_ok, additional_ok, galvanize_ok, grand_ok])


def main():
    print("\n")
    print("╔" + "═"*58 + "╗")
    print("║" + " Backend Tests - Custom Product Pricing ".center(58) + "║")
    print("╚" + "═"*58 + "╝")
    
    tests = [
        ("Forming Coefficient", test_pipe_with_forming),
        ("Overhead Calculation", test_overhead_calculation),
        ("Additional Items Excluded", test_additional_items_excluded_from_overhead),
        ("Grand Total Components", test_grand_total_includes_all),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n❌ خطا: {e}")
            import traceback
            traceback.print_exc()
            results.append((name, False))
    
    # خلاصہ
    print("\n" + "="*60)
    print("📋 خلاصہ Backend Tests:")
    print("="*60)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = "✅" if result else "❌"
        print(f"{status} {name}")
    
    print(f"\n🎯 کل: {passed}/{total}")
    
    if passed == total:
        print("\n🎉 تمام Backend تست‌ها موفق شدند!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} تست ناموفق")
        return 1


if __name__ == "__main__":
    sys.exit(main())
