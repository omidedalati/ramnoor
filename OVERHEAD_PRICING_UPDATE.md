# تحدیث نرخ سربار هر محصول (Per-Product Overhead Pricing)

## خلاصه تغییرات
سیستم تغییر یافته تا هر محصول ارشیو‌شده دارای نرخ سربار **خودش** باشد به جای استفاده از تنظیمات سراسری (Global Settings).

---

## فایل‌های تغییر‌یافته

### 1. **Database Model** (`core/models.py`)
```python
# قبل: سربار در CustomProductSettings (تنظیمات سراسری)
# بعد: سربار در CustomProductArchive (برای هر محصول)

class CustomProductArchive(db.Model):
    # اضافه‌شده:
    overhead_percent = db.Column(db.Float, nullable=False, default=0.0)
```

**توضیح**: اضافه‌کردن فیلد `overhead_percent` به جدول `custom_product_archive` تا هر محصول درصد سربار خودش را داشته باشد.

---

### 2. **Backend Service** (`core/archive_service.py`)

#### تابع `archive_product()`
- **اضافه‌شد**: پارامتر `overhead_percent: float = 0.0`
- **هدف**: هنگام ذخیره محصول در ارشیو، درصد سربار هم ذخیره شود

```python
def archive_product(
    # ... دیگر پارامترها ...
    overhead_percent: float = 0.0,  # نو
) -> CustomProductArchive:
    archive = CustomProductArchive(
        # ... دیگر فیلدها ...
        overhead_percent=overhead_percent,
    )
```

#### تابع `recompute_archives_for_dataset_update()`
- **تغییر**: به جای خواندن درصد سربار از BOM، از `arch.overhead_percent` استفاده می‌کند
- **قبل**: 
  ```python
  for ln in bom:
      if ln.get("line_kind") == "overhead":
          overhead_percent = float(ln.get("qty") or 0.0)
  ```
- **بعد**:
  ```python
  overhead_percent = arch.overhead_percent or 0.0
  ```

---

### 3. **User API Routes** (`user/archive_routes.py`)

#### `api_archive_product()` - بروزرسانی
- **اضافه‌شد**: خواندن `overhead_percent` از request
- **ارسال‌شد**: `overhead_percent` به تابع `archive_product()`

```python
overhead_percent = float(data.get("overhead_percent") or 0)
archive = archive_product(
    # ... دیگر پارامترها ...
    overhead_percent=overhead_percent,
)
```

#### ✨ **نقطه پایانی جدید**: `api_update_archive_overhead()`
- **مسیر**: `POST /archive/api/archive/<archive_id>/update-overhead`
- **هدف**: بروزرسانی سربار و محاسبه دوباره قیمت
- **Request**:
  ```json
  {
    "overhead_percent": 10
  }
  ```
- **Response**:
  ```json
  {
    "ok": true,
    "message": "سربار بروزرسانی شد",
    "old_price": 1000000,
    "new_price": 1100000,
    "overhead_percent": 10,
    "archive_id": 123
  }
  ```

---

### 4. **Admin Routes** (`admin/archive_routes.py`)
- **اضافه‌شد**: استخراج `overhead_percent` از form
- **بروزرسانی‌شد**: ارسال `overhead_percent` به `archive_product()`

```python
overhead_percent = float(request.form.get("overhead_percent") or 
                        (item.overhead_percent if hasattr(item, 'overhead_percent') else 0) or 0)
new_arch = archive_product(
    # ...
    overhead_percent=overhead_percent,
)
```

---

### 5. **Frontend Template** (`templates/user/archive_item_detail.html`)

#### الف) **نمایش سربار در سایدبار**
```html
<!-- Overhead Settings Card -->
<div class="border-t border-slate-300/40 pt-3 mt-3">
  <div class="flex items-center justify-between mb-2">
    <p class="text-[10px] font-bold text-slate-600 uppercase">سربار</p>
    <button id="editOverheadBtn" class="...">ویرایش</button>
  </div>
  <p id="overhead-display" class="text-lg font-bold text-slate-900 font-mono">
    {{ "{:.1f}".format(item.overhead_percent or 0) }}%
  </p>
</div>
```

#### ب) **مودال ویرایش سربار**
```html
<div id="overheadModal" class="modal">
  <div class="modal-content">
    <div class="modal-header">ویرایش سربار</div>
    <div class="modal-form">
      <div class="form-group">
        <label for="overheadInput">درصد سربار</label>
        <input id="overheadInput" type="number" min="0" max="100" step="0.1" />
      </div>
      <small>قیمت جدید به‌طور خودکار محاسبه خواهد شد</small>
    </div>
    <div class="modal-buttons">
      <button id="cancelOverheadBtn" class="cancel-btn">بازگشت</button>
      <button id="saveOverheadBtn" class="save-btn">ذخیره</button>
    </div>
  </div>
</div>
```

#### ج) **JavaScript Handler**
```javascript
// کاربر بر روی دکمه "ویرایش" کلیک می‌کند
editBtn.addEventListener('click', () => {
  modal.classList.add('active');
});

// کاربر مقدار سربار را وارد کرده و "ذخیره" را می‌زند
saveBtn.addEventListener('click', async () => {
  const response = await fetch(`/archive/api/archive/${archiveId}/update-overhead`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ overhead_percent: overhead })
  });
  
  const data = await response.json();
  if (data.ok) {
    display.textContent = `${overhead.toFixed(1)}%`;
    priceEl.textContent = newPrice.toLocaleString('fa-IR');
    modal.classList.remove('active');
  }
});
```

---

## نحوه استفاده

### برای کاربر نهایی:
1. وارد صفحه جزئیات محصول ارشیو‌شده شوند
2. در سایدبار، کارت "سربار" را ببینند
3. بر روی دکمه "ویرایش" کلیک کنند
4. درصد سربار جدید را وارد کنند (مثلاً 10%)
5. دکمه "ذخیره" را بزنند
6. قیمت خودکار محاسبه و بروزرسانی می‌شود

### برای توسعه‌دهنده:
- **API جدید**: `POST /archive/api/archive/{id}/update-overhead`
- **Field جدید**: `CustomProductArchive.overhead_percent`
- **Function بروزرسانی**: `archive_product()` اکنون `overhead_percent` می‌پذیرد

---

## اطلاعات مهم

✅ **بروزرسانی DB خودکار**: 
- هیچ migration دستی لازم نیست
- `db.create_all()` در `app.py` column جدید را خودکار ایجاد خواهد کرد

✅ **Backward Compatible**: 
- field `overhead_percent` مقدار پیش‌فرض 0.0 دارد
- محصولات قدیم خودکار overhead 0% خواهند داشت

✅ **محاسبه قیمت**: 
- سرور سربار را محاسبه می‌کند
- فرانت صرفاً واسط ارائه‌دهنده است

---

## خلاصه منطقی

| مورد | قبل | بعد |
|------|------|------|
| **منبع سربار** | تنظیمات سراسری (CustomProductSettings.overhead_default_percent) | هر محصول (CustomProductArchive.overhead_percent) |
| **ویرایش** | از طریق پنل تنظیمات برای تمام محصولات | از طریق صفحه جزئیات برای هر محصول جداگانه |
| **تأثیر** | تمام محصولات | فقط محصول جاری |
| **persistence** | در جدول custom_product_settings | در جدول custom_product_archive |

---

## فایل‌های اصلاح‌شده - خلاصه

✅ `core/models.py` - اضافه: `overhead_percent` به `CustomProductArchive`
✅ `core/archive_service.py` - بروزرسانی: `archive_product()` و `recompute_archives_for_dataset_update()`
✅ `user/archive_routes.py` - اضافه: `api_update_archive_overhead()` + بروزرسانی `api_archive_product()`
✅ `admin/archive_routes.py` - بروزرسانی: `archive_product()` calls
✅ `templates/user/archive_item_detail.html` - اضافه: UI overhead editor + modal + JS handler

---

## نکات فنی

- **فرانت**: HTML + JavaScript (بدون framework)
- **بک**: Flask + SQLAlchemy
- **DB**: SQLite (column جدید float)
- **محاسبات**: `compute_pricing()` از `core.custom_product_pricing` استفاده می‌کند
- **خطاهندلینگ**: هر دو سرور و کلاینت validation دارند

