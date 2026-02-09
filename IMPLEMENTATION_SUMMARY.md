# اضافہ Items من دسته‌های دیگر - Implementation Summary

## تاریخ: 1 فوریه 2026

### خلاصه تغييرات

یک سیستم اضافہ کیا گیا تاکہ کاربران محصولات سفارشی میں اقلام از دسته‌های دیگر (سرچراغ، کاور، سایر) شامل کر سکیں۔

---

## 1. Backend (Python)

### فایل: `user/archive_routes.py`

**اضافہ شده:**
- **API Endpoint**: `/archive/api/archived-products/<group_slug>`
  - **GET request** قبول کردہ
  - **Query params**: 
    - `subcategory_slug` (optional)
  - **Response**: JSON array از محصولات ارشیو کے ساتھ:
    - `id`, `product_code`, `product_name`, `product_desc`
    - `group_slug`, `subcategory_slug`
    - `final_price`, `total_weight_kg`, `bom_json`

**مقصد**: فرانت‌اند کو اجازت دینا مختلف دسته‌ها سے محصولات لوڈ کریں۔

---

## 2. Frontend - HTML/UI

### فایل: `templates/user/custom_product.html`

#### 2.1 UI اضافہ (Lines ~530-550)

**نیا Section**: "اقلام اضافی"
- `additionalCategorySelect` - Dropdown: سرچراغ / کاور / سایر
- `additionalProductsContainer` - Hidden container
- `additionalProductSelect` - Dropdown برای محصولات انتخابی دسته سے
- `addAdditionalItemBtn` - Button اضافہ کرنے کے لیے

---

## 3. Frontend - JavaScript

### فایل: `templates/user/custom_product.html`

#### 3.1 State Variables (Lines ~1355-1358)

```javascript
const additionalItemsByCategory = {
  head: [],   // سرچراغ
  cover: [],  // کاور
  other: []   // سایر
};
```

#### 3.2 Helper Functions (Lines ~1428)

```javascript
function isAdditionalItem(l) { return String(l.line_kind) === "additional_item"; }
```

#### 3.3 Event Handlers (Lines ~3045-3140)

**`additionalCategorySelect` onChange:**
- Map category to group_slug
- Fetch products via `/archive/api/archived-products/<group_slug>`
- Populate `additionalProductSelect`

**`addAdditionalItemBtn` onClick:**
- Get selected product
- Call `addAdditionalItemToList(category, product)`
- Re-render BOM

#### 3.4 Functions

**`renderAdditionalProductsList()`**
- Populate `additionalProductSelect` dropdown

**`addAdditionalItemToList(category, product)`**
- Create line object with:
  - `line_kind: "additional_item"`
  - Reference to original product
  - Stored price and weight
- Add to `bom` array

#### 3.5 Display Logic - renderBom() (Lines ~2110-2150)

**نیا handler برای اضافی items:**
- Check `isAdditionalItemRow`
- Display:
  - عنوان از محصول اصلی
  - قیمت فی (از اصلی)
  - وزن (از اصلی)
  - Badge: "اضافی" + category label

#### 3.6 Calculations - computeTotals() (Lines ~1920-1940)

**نیا logic:**
```javascript
if (isAdditionalItem(line)) {
  const qty = Math.max(0, num(line.qty, 1));
  subtotalBeforeOverhead += Math.round(qty * num(line.unit_price, 0));
  totalWeight += num(line.weight_kg, 0);
}
```

---

## 4. Data Structure

### اضافی Item Object

```javascript
{
  line_id: "L..." + unique_id,
  line_key: `additional-${category}-${product_id}`,
  line_kind: "additional_item",
  title: product.product_name,
  description: product.product_desc,
  category: "head" | "cover" | "other",
  original_id: product.id,           // Reference to archive product
  original_price: product.final_price,
  original_weight_kg: product.total_weight_kg,
  bom_json: product.bom_json,        // Original BOM
  qty: 1,
  unit_price: product.final_price,   // Current price
  weight_kg: product.total_weight_kg // Current weight
}
```

---

## 5. Workflow

### استعمال کنندہ کے نقطہ نظر سے:

1. **صفحہ کھول**: سفارشی محصول پیج لوڈ ہو
2. **Category انتخاب کریں**: "اقلام اضافی" → دسته انتخاب کریں
3. **محصول انتخاب کریں**: Dropdown بند ہو، منتخب دسته سے محصولات دکھائے جائیں
4. **اضافہ کریں**: + بٹن دبائیں
5. **نتیجہ**: محصول BOM میں شامل ہو
6. **مقدار**: ضرورت کے مطابق qty تبدیل کریں
7. **حساب**: قیمت اور وزن خودکار حساب ہو

---

## 6. Key Features

✅ **Dynamic Loading**: API کے ذریعے محصولات لوڈ  
✅ **Price Tracking**: ہر اضافی item کی قیمت محفوظ  
✅ **Weight Calculation**: کل وزن میں شامل  
✅ **Flexible Qty**: ہر اضافی item کی مقدار تبدیل ہو سکے  
✅ **Visual Distinction**: بیج سے "اضافی" چیزوں کو علاحدہ دکھایا  
✅ **Data Persistence**: Form submission میں شامل  

---

## 7. Potential Improvements

- [ ] Category-wise subtotals
- [ ] Remove button برای اضافی items
- [ ] Bulk add: متعدد items ایک ساتھ
- [ ] Search/filter دسته کے اندر
- [ ] Price history/updates notification
- [ ] Mobile UI optimization

---

## 8. Testing Checklist

- [ ] API endpoint responds correctly
- [ ] Dropdown loads products
- [ ] Adding item updates BOM
- [ ] Price calculates correctly
- [ ] Weight includes additional items
- [ ] Form submission includes additional items
- [ ] Removing additional item works
- [ ] Qty changes update totals
- [ ] Multi-category items work together

---

## نوٹس

- **Group Slugs**: ہمیں یہ معلوم کرنا ہے:
  - سرچراغ → `serchraagh` یا `head`؟
  - کاور → `cover`
  - سایر → `other`

- **Backend Support**: ضروری ہے کہ بیک‌اند additional items کو handle کر سکے جب BOM save ہو۔

---
