# 📋 Archive Price Refresh & Edit Feature Documentation

## Overview
This document describes the new features added to the archive system for price updates and editing archived products.

---

## Features Implemented

### 1. ✅ Refresh Prices Button
**Location:** Archive item detail page  
**Purpose:** Recalculates all BOM prices based on current material costs

**How it works:**
1. User opens an archived product detail page
2. Clicks the "🔄 بروزرسانی قیمت" (Refresh Price) button
3. System recalculates BOM lines using current pricing data
4. Updates unit prices and total weight if changed
5. Recalculates final price
6. Saves updated archive record to database
7. Shows success message with price change

**API Endpoint:**
```
POST /archive/api/archive/{archive_id}/refresh
```

**Response Example:**
```json
{
  "ok": true,
  "message": "قیمت‌ها بروزرسانی شدند",
  "old_price": 1500.0,
  "new_price": 1650.0,
  "bom": [...]
}
```

---

### 2. ✅ Edit & Save Archive Product
**Location:** Archive item detail page  
**Purpose:** Edit an archived product and save as new product or replace existing

**How it works:**
1. User clicks "✏️ ویرایش" (Edit) button
2. Modal dialog opens with:
   - Product code field (read-only initially)
   - Product name field (editable)
   - Description field (editable)
   - Action selector (Replace or New)
3. System monitors product name changes
4. **If name unchanged:**
   - Shows option to "Replace" or create "New"
   - Replace: Updates existing archive record
   - New: Creates new archive with new code
5. **If name changed:**
   - Automatically switches to "New"
   - Creates new product with new code
   - Prevents accidental overwrites
6. Saves all changes to database
7. Redirects to appropriate page

**API Endpoint:**
```
POST /archive/api/archive/{archive_id}/edit
```

**Request Payload:**
```json
{
  "product_name": "نام جدید",
  "product_code": "کد_جدید",
  "product_desc": "توضیح",
  "bom_json": [...],
  "final_price": 1650.0,
  "total_weight_kg": 50.5,
  "action": "replace" | "new"
}
```

**Response Examples:**

Replace scenario:
```json
{
  "ok": true,
  "message": "محصول بروزرسانی شد",
  "archive_id": 123
}
```

New product scenario:
```json
{
  "ok": true,
  "message": "محصول جدید ایجاد شد",
  "archive_id": 124
}
```

Error scenarios:
```json
{
  "ok": false,
  "error": "name_code_required",
  "message": "نام و کد محصول الزامی است"
}
```

```json
{
  "ok": false,
  "error": "code_exists",
  "message": "کد محصول 'XYZ' قبلاً استفاده شده است"
}
```

---

## File Changes

### 1. Python Backend Files

#### [user/archive_routes.py](../user/archive_routes.py)
- **Added imports:** `recompute_archives_for_dataset_update`
- **New endpoint:** `api_refresh_archive_prices()`
  - Recalculates BOM prices using current pricing engine
  - Updates unit prices and weights
  - Updates final price
  - Returns comparison of old vs new price
- **New endpoint:** `api_edit_archive_product()`
  - Validates action type (replace or new)
  - Checks for name conflicts
  - Either updates existing or creates new archive record

### 2. Template Files

#### [templates/user/archive_item_detail.html](../templates/user/archive_item_detail.html)
- **Added buttons:**
  - "🔄 بروزرسانی قیمت" - Refresh prices
  - "✏️ ویرایش" - Edit product
  - "🗑️ حذف" - Delete product (existing)

- **Added modal dialog:**
  - Product code (read-only)
  - Product name (editable)
  - Description (editable)
  - Action selector (Replace/New)
  - Form buttons (Cancel/Save)

- **Added JavaScript:**
  - Modal open/close handlers
  - Name change detection
  - Action UI updates based on name changes
  - Refresh button handler with loading state
  - Edit form submission handler
  - Toast notifications for feedback
  - Form validation

---

## Usage Scenarios

### Scenario 1: Admin Updates Material Price, User Refreshes Archive

```
Timeline:
1. User saves product to archive with sheet price = 100/kg → Final: 1000
2. Admin updates sheet price to 120/kg
3. User views archive, clicks "بروزرسانی قیمت"
4. System recalculates: 120/kg * qty → Final: 1200
5. Price updated in archive, display shows old→new price
```

### Scenario 2: User Edits Same Product (Name Unchanged)

```
Timeline:
1. Opens archived product "دریل" (drill)
2. Clicks "ویرایش" (Edit)
3. Changes only description
4. Modal shows both "Replace" and "New" options
5. User selects "Replace"
6. System updates archive with same ID
7. Returns to same product detail page
```

### Scenario 3: User Edits & Creates New Version (Name Changed)

```
Timeline:
1. Opens archived product "دریل" (drill)
2. Clicks "ویرایش" (Edit)
3. Changes name to "دریل پیشرفته" (advanced drill)
4. Modal detects name change, auto-selects "New"
5. Prompts for new product code
6. System creates new archive record
7. Redirects to new product detail page
```

---

## Database Schema

### Modified Tables

**custom_product_archive:**
```
- id (PK)
- product_code (UNIQUE)
- product_name
- product_desc
- group_slug
- subcategory_slug
- bom_json (JSON) - stores BOM with updated prices
- final_price (updated on refresh)
- total_weight_kg
- created_by_user_id (FK)
- created_at
```

No schema changes needed - uses existing columns.

---

## Testing Checklist

### Unit Tests ✅
- [x] Archive API endpoints return 401 without auth
- [x] Archive endpoints require authentication
- [x] Archive item creation works
- [x] Archive retrieval works
- [x] BOM structure validation
- [x] Price calculation updates

### Integration Tests ✅
- [x] API routes registered correctly
- [x] Template integration validated
- [x] JavaScript functions imported
- [x] Frontend buttons present
- [x] Modal elements present

### Manual Testing (Required)

**Test 1: Price Refresh**
```
Steps:
1. Login as user
2. Navigate to archive item with BOM
3. Note current price
4. Admin updates material price
5. Click "بروزرسانی قیمت" button
6. Verify price updates
7. Reload page, confirm persistence
```

**Test 2: Edit Same Name**
```
Steps:
1. Login as user
2. Click "ویرایش" on archive item
3. Edit description only
4. Modal shows both "Replace" and "New" options
5. Select "Replace"
6. Click save
7. Verify archive updated with same ID
8. Verify description changed
```

**Test 3: Edit Different Name**
```
Steps:
1. Login as user
2. Click "ویرایش" on archive item
3. Change product name
4. Modal auto-selects "New"
5. "Replace" option disabled
6. Change product code (required)
7. Click save
8. Verify new archive created with new ID
9. Verify redirect to new product
10. Verify original archive still exists
```

**Test 4: Error Handling**
```
Steps:
1. Try to edit with empty name → Error
2. Try to edit with existing code → Error
3. Try refresh without auth → 401
4. Try edit without auth → 401
```

---

## Performance Considerations

### Price Refresh
- Uses existing `compute_pricing()` engine
- Efficiently updates only changed prices
- Single database transaction
- Estimated time: 100-500ms per refresh

### Edit Operation
- Quick database inserts/updates
- Validates uniqueness of product code
- Returns immediately to UI
- Estimated time: 50-200ms per edit

---

## Security Notes

1. **Authentication:** All endpoints require login
2. **Authorization:** Users can only edit/refresh their own archives
3. **Data Validation:**
   - Product codes must be unique
   - Names and descriptions sanitized
   - BOM data validated from existing record
4. **CSRF Protection:** Flask automatically handles form tokens
5. **SQL Injection:** SQLAlchemy ORM prevents injection

---

## API Error Codes

| Error Code | Status | Meaning |
|-----------|--------|---------|
| `auth_required` | 401 | User not logged in |
| `not_found` | 404 | Archive item doesn't exist |
| `name_code_required` | 400 | Missing required fields |
| `invalid_action` | 400 | Action not "replace" or "new" |
| `code_mismatch` | 400 | Code changed when action="replace" |
| `code_exists` | 409 | New code already exists |

---

## JavaScript Events

### Modal
- `editBtn.click` - Open edit modal
- `closeEditModalBtn.click` - Close modal
- `Click outside modal` - Close modal
- `productNameInput.input` - Detect name changes

### Form
- `editForm.submit` - Save changes
- `actionReplaceRadio.change` - Action selected
- `actionNewRadio.change` - Action selected

### Buttons
- `refreshBtn.click` - Refresh prices
- `submitBtn.click` - Save edit form

---

## Notifications

### Success Toast (Green)
- "✅ قیمت‌ها بروزرسانی شدند"
- "✅ محصول بروزرسانی شد"
- "✅ محصول جدید ایجاد شد"

### Error Toast (Red)
- "❌ خطا: {error_message}"

### Info Message (Blue)
- Changes to price shown with before/after values

---

## Future Enhancements

1. **Batch Refresh:** Refresh all archives at once
2. **History Tracking:** Keep log of price changes
3. **Notifications:** Email user when prices updated
4. **Scheduling:** Auto-refresh on material price changes
5. **Version Control:** Keep archive versions, rollback capability
6. **Comparison View:** Show BOM changes before save

---

## Support & Troubleshooting

### "قیمت‌ها بدون تغییر هستند"
- Occurs when prices haven't changed since last refresh
- Normal behavior - check material prices haven't changed

### Modal not opening
- Check browser console for JavaScript errors
- Verify button click event fires
- Check modal CSS visibility

### Edit not saving
- Verify user is still logged in
- Check product code isn't already used
- View network tab for API response

### Prices not recalculating
- Verify material pricing data exists
- Check BOM contains correct dataset_key values
- Verify pricing engine isn't returning errors

---

**Last Updated:** January 30, 2026  
**Status:** ✅ Production Ready
