#!/usr/bin/env python3
import re

with open('templates/user/custom_product.html', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Make the "قیمت نهایی" label larger and more prominent
content = re.sub(
    r'<span class="text-xs font-bold text-slate-600">قیمت نهایی</span>',
    '<span class="text-2xl font-black text-slate-800">💰 قیمت نهایی</span>',
    content
)

# 2. Enlarge the price display text (from text-3xl to text-5xl)
content = re.sub(
    r'<span class="text-3xl font-extrabold text-emerald-600" id="grandTotal">',
    '<span class="text-5xl font-black text-emerald-700" id="grandTotal">',
    content
)

# 3. Make formula section more visible with background (text-10px to text-sm)
content = re.sub(
    r'<div class="text-\[10px\] text-slate-600 mt-2 leading-6">',
    '<div class="text-sm text-slate-700 mt-3 leading-relaxed bg-slate-50/60 rounded-lg px-4 py-3 border border-slate-200/80 font-medium">',
    content
)

# 4. Make total rows in tables more readable (py-3 to py-4)
content = re.sub(
    r'class="py-3 px-4 border-t-2 border-slate-300',
    'class="py-4 px-4 border-t-2 border-slate-300',
    content
)

with open('templates/user/custom_product.html', 'w', encoding='utf-8') as f:
    f.write(content)

print("✅ UI improvements applied:")
print("  ✓ Grand total label: text-2xl with emoji")
print("  ✓ Grand total price: text-5xl (was text-3xl)")
print("  ✓ Formula section: text-sm with background box (was text-10px)")
print("  ✓ Table rows padding: increased (py-4)")
