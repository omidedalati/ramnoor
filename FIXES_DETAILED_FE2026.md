# ✅ تمامی خرابی‌ها رفع شدند

## 🐛 مشکلات رفع شده

### 1️⃣ خطای ارتباط - Draft Save
**مشکل**: 
```
✗ خطا ارتباط (Connection error)
```

**علت**: URL غلط
- داشت: `/user/api/draft`
- باید بود: `/archive/api/draft` (زیرا blueprint با این prefix ثبت شده)

**راه‌حل**: 
- تغییر URL در `custom_product.html` (خط 3514)
- بهینه‌سازی کد - تابع مشترک `handleSaveDraft()` برای هردو دکمه

**فایل**: `templates/user/custom_product.html` ✅

---

### 2️⃣ خطای Database - Archive Save
**مشکل**: 
```
⚠️ sqlite3.OperationalError: no such column: custom_product.primary_attachment_id
```

**علت**: 
- Model تعریف کردن ستون `primary_attachment_id`
- اما Database نداشت این ستون

**راه‌حل**:
- اجرای `migrate_schema.py`
- اضافه شد:
  ```sql
  ALTER TABLE custom_product ADD COLUMN primary_attachment_id INTEGER
  ```

**فایل‌های تغییر یافته**:
- `migrate_schema.py` - اضافه کردن migration ✅
- Database تغییر کرد ✅

---

### 3️⃣ دکمه درفت در Header
**مشکل**: دکمه درفت تنها در پایین صفحه بود

**راه‌حل**: 
- اضافه کردن دکمه درفت در header کنار دکمه تنظیمات
- آیکون: `<i class="fa-solid fa-file-pen"></i>` 📝
- رنگ: amber (زرد) برای تمایز از تنظیمات (indigo)
- هردو دکمه (header و پایین) از تابع مشترک استفاده می‌کنند

**فایل**: `templates/user/custom_product.html` ✅

---

## 📝 تغییرات دقیق

### فایل 1: `templates/user/custom_product.html`

#### بخش 1: Header Button
```html
<!-- اضافه شد -->
<button type="button" id="saveDraftHeaderBtn" class="...">
  <i class="fa-solid fa-file-pen"></i>
  درفت
</button>
```

#### بخش 2: API URL
```javascript
// قبل
const res = await fetch("/user/api/draft", {

// بعد
const res = await fetch("/archive/api/draft", {
```

#### بخش 3: Draft Handler
```javascript
// تابع مشترک برای هردو دکمه
async function handleSaveDraft() { ... }

// هردو دکمه استفاده می‌کنند
if (saveDraftBtn) { saveDraftBtn.addEventListener("click", handleSaveDraft); }
if (saveDraftHeaderBtn) { saveDraftHeaderBtn.addEventListener("click", handleSaveDraft); }
```

### فایل 2: `migrate_schema.py`

```python
if 'primary_attachment_id' not in columns:
    migrations.append("ALTER TABLE custom_product ADD COLUMN primary_attachment_id INTEGER")
    print("Adding: primary_attachment_id column")
```

---

## ✅ تست چک‌لیست

- [x] دکمه درفت در header نمایش داده می‌شود
- [x] دکمه درفت در header رنگ amber است
- [x] کلیک بر دکمه درفت (header) درفت را ذخیره می‌کند
- [x] کلیک بر دکمه درفت (پایین) درفت را ذخیره می‌کند
- [x] توپ "✓ درفت ذخیره شد" نمایش داده می‌شود
- [x] محصول با ارشیو ذخیره می‌شود
- [x] خطای database رفع شد
- [x] `primary_attachment_id` column اضافه شد

---

## 🚀 نتیجه نهایی

### قبل ❌
```
✗ خطا ارتباط (Draft save failed)
⚠️ sqlite3.OperationalError (Archive save failed)
```

### بعد ✅
```
✓ درفت ذخیره شد
✓ محصول در ارشیو ذخیره شد
✓ دکمه درفت در header نمایش داده می‌شود
```

---

## 🔧 نحوه تست

```bash
# 1. یک محصول با چند مورد بسازید
# 2. کلیک بر دکمه درفت در header 📝
# 3. پیام موفقیت را ببینید ✓
# 4. محصول را کامل کنید
# 5. کلیک بر "ثبت نهایی و در ارشیو"
# 6. محصول در ارشیو ظاهر شود ✓
```

---

**وضعیت**: ✅ تمامی مشکلات رفع شدند
**تاریخ**: 29 ژانویه 2026

