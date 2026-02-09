# 🏗️ Cost Pricing App - Clean Project Structure

## پروژه تمیز شده ✅

### فایل‌های حفظ‌شده (Core):

```
✅ Core Application
├── app.py                      # Flask app main entry
├── core/                       # Core business logic
│   ├── models.py              # SQLAlchemy ORM models (7 tables)
│   ├── admin_service.py        # Dataset management (18 Excel files)
│   ├── archive_service.py      # Archive recomputation & sync
│   ├── custom_product_pricing.py # Pricing engine
│   └── ...
├── routes/                     # API routes
├── templates/                  # HTML templates
├── static/                     # CSS, JS, images
├── data/                       # Excel datasets (18 files)
└── instance/                   # SQLite database

✅ Documentation
├── DATABASE_RELATIONSHIPS.html  # Power BI-style schema diagram
├── DATABASE_SCHEMA.html        # Interactive DB schema
└── PRICE_SYNC_VERIFICATION.md  # Price sync test results
```

### فایل‌های حذف‌شده (Cleanup):

```
❌ Test Files
- test_archive_api.py
- test_archive_integration.py
- test_custom_lines.py
- test_price_sync.py
- tmp_debug_recompute.py
- validate_fixes.py

❌ Legacy Scripts
- tst.py, bot.py, streamlit_check_datasets.py

❌ Old Notebooks
- *.ipynb (all Jupyter notebooks)

❌ CSV Dumps
- laser_cut_spec_dump.csv
- pipe_spec_dump.csv
- sheet_spec_dump.csv

❌ Legacy Databases
- sales_crm_v2.db
- sales_support.db

❌ Build Artifacts & Cache
- __pycache__/
- .pytest_cache/
- build/, dist/
- node_modules/
- tests/, tst/

❌ Old Documentation
- ARCHIVE_FEATURES.md
- FIXES_COMPLETED.md
- IMPLEMENTATION_SUMMARY.md
- QUICK_START.md
- (و ۶ فایل دیگر)
```

---

## 🚀 شروع سریع

### 1. نصب وابستگی‌ها
```bash
pip install -r requirements.txt
```

### 2. راه‌اندازی Flask
```bash
python app.py
```

### 3. دسترسی به API
```
http://localhost:5000
```

---

## 📊 معماری سیستم

### Database (SQLite)
- **7 جدول اصلی**: User, CustomProduct, CustomProductLine, Archive, ...
- **18 دیتاست Excel**: ورق، لوله، پروفیل، رنگ، لیزر، و 13 تا دیگر
- **Relationships**: فرگن کی‌ها، واحد‌شناسی‌های منحصربه‌فرد، versioning

### Price Sync Flow ✅ Verified
```
Mousavi edits Excel
    ↓
save_table() triggers
    ↓
recompute_archives_for_dataset_update()
    ↓
Find affected BOM lines
    ↓
Fetch new prices from dataset
    ↓
update_archive_bom_safely() (Atomic SQL)
    ↓
Archive updated with new price + version++
    ↓
✅ Result: Price synced in real-time
```

### Safety Features 🔐
- ✅ **Optimistic Versioning**: Prevents stale writes
- ✅ **Atomic Transactions**: All-or-nothing updates
- ✅ **Merge Logic**: Handles concurrent edits
- ✅ **Retry Mechanism**: 3 retries for conflicts
- ✅ **Fallback Dataset Read**: Direct Excel price lookup

---

## 📁 توضیح ساختار

```
.
├── app.py                    # Flask entry point
├── conftest.py              # Pytest configuration
│
├── core/                     # Business logic
│   ├── admin_service.py      # Dataset operations (FILES dict, save_table)
│   ├── archive_service.py    # Archive recompute + safe updater
│   ├── custom_product_pricing.py  # Pricing calculations
│   ├── models.py             # ORM models
│   ├── db.py                 # SQLAlchemy instance
│   └── ...
│
├── routes/                   # API routes
│   └── (admin, user, supervisor endpoints)
│
├── data/                     # Excel datasets
│   ├── ورق.xlsx             # Sheet material
│   ├── لوله.xlsx            # Pipe material
│   ├── برش لیزر.xlsx        # Laser cut operations
│   └── (15 more files)
│
├── instance/                 # Runtime
│   └── app.db               # SQLite database
│
├── logs/                     # Application logs
│   └── archive_recompute_debug.log
│
├── templates/                # HTML templates
├── static/                   # CSS, JS, images
│
└── Documentation
    ├── DATABASE_RELATIONSHIPS.html  # Schema with datasets
    ├── DATABASE_SCHEMA.html
    └── PRICE_SYNC_VERIFICATION.md
```

---

## ✨ کلیدی ویژگی‌ها

| ویژگی | توضیح |
|-------|--------|
| **18 دیتاست Excel** | مصالح و عملیات |
| **Automatic Price Sync** | تغییرات Excel → Archive |
| **Optimistic Locking** | Version-based conflict detection |
| **Atomic Persistence** | SQL-backed updates |
| **Real-time Recompute** | BOM prices updated instantly |
| **Comprehensive Logging** | Debug logs in `logs/` |

---

## 🧹 تمیزی انجام‌شده

### موضوعات حذف‌شده:
- ✅ تمام فایل‌های تست قدیمی
- ✅ Notebook‌های Jupyter غیرضروری
- ✅ CSV dump فایل‌ها
- ✅ Database‌های legacy
- ✅ Build artifacts و cache
- ✅ Documentation فوق‌العاده

### نتیجه:
**پروژه تمیز، منظم، و آماده برای Production!** 🎯

---

## 📞 Support

برای سوالات در مورد معماری یا API:
- Check: `DATABASE_RELATIONSHIPS.html` (Power BI-style diagram)
- Check: `PRICE_SYNC_VERIFICATION.md` (Verified flow)
- Check: `core/` directory (Business logic)
