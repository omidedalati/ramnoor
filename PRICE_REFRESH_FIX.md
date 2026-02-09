# Archive Price Refresh - Debugging & Fix

## Problem Identified
Archive pages (group and item detail) had price refresh scripts that were **failing silently** without logging. The old code didn't report errors when API calls failed, making it impossible to diagnose the issue.

## Root Issues Fixed

1. **Silent Failures**: Old IIFE scripts had no console logging - failures weren't visible
2. **Formatting Mismatch**: Was comparing with string comparisons that could fail due to different number formats
3. **Timing Issues**: Scripts might run before DOM elements were fully rendered
4. **Missing Accept Header**: Added `'Accept': 'application/json'` header (matching custom_product.html pattern)

## Changes Made

### archive_group.html
- **Removed**: Old silent IIFE (lines 230-255) that had no logging
- **Added**: New `refreshArchiveGroupPrices()` function with comprehensive logging
- **Features**:
  - Console logs at every step for debugging
  - 100ms delay to ensure DOM is ready
  - Always updates prices (even if they appear unchanged)
  - Persian numeral formatting (`fa-IR`)
  - Includes `Accept` header in fetch

### archive_item_detail.html
- **Enhanced**: Inline price refresh script with detailed logging
- **Features**:
  - Console logs for all operations
  - 100ms delay before first refresh attempt
  - DOMContentLoaded listener for fallback
  - Manual refresh button wiring with spinner
  - Persian numeral formatting (`fa-IR`)

### user/archive_routes.py
- **API Endpoint**: `/archive/api/archived-products/prices` (POST)
- **Already working**: Returns `{ ok: true, items: [{id, final_price, total_weight_kg}, ...] }`
- **Auth required**: Uses session authentication (same as archive pages)

## Testing Instructions

### Step 1: Check Console Logs
1. Open browser at: `http://127.0.0.1:5050/archive/group/pole`
2. Press **F12** to open Developer Tools
3. Go to **Console** tab
4. Press **F5** to refresh page
5. Look for messages starting with `[ArchiveGroup]` - you should see:
   - `Page load, readyState: ...`
   - `Calling refreshArchiveGroupPrices after 100ms delay`
   - `Starting auto-refresh...`
   - `Found N price elements`
   - `Extracted IDs: [...]`
   - `Calling API with IDs: [...]`
   - `API response status: 200`
   - `API data: {ok: true, items: [...]}`
   - `Mapped ID ... => price ...`
   - `Updating ID ... old: ... new: ...`
   - `Auto-refresh completed successfully`

### Step 2: Check Archive Item Detail
1. Navigate to: `http://127.0.0.1:5050/archive/item/8`
2. Open Console (F12)
3. Refresh page (F5)
4. Look for messages starting with `[ArchiveDetail]`:
   - `Init: archiveId= ... priceEl exists= true`
   - `Calling refreshPrice after 100ms`
   - `refreshPrice() called`
   - `Fetching with payload: ...`
   - `API response status: 200`
   - `API data: {ok: true, items: ...}`
   - `Updating price to: ...`

### Step 3: Manual Refresh Button (Item Detail)
1. On the item detail page, click the refresh button (بروزرسانی قیمت)
2. Should show spinner briefly
3. Console should show `refreshPrice() called` again

### Step 4: Verify Prices Update
1. Change a price in admin panel
2. Refresh the archive pages
3. New prices should appear immediately
4. Console logs should show the updated values

## Expected Behavior

**Before fix:**
- Archive pages show stale prices
- Console has no relevant logs
- Silent failures when API calls fail
- No way to diagnose issues

**After fix:**
- Archive pages show live prices from database
- Console shows detailed logs of the refresh process
- Any errors are clearly visible
- Prices update automatically on page load
- Manual refresh button works on detail page

## If Prices Still Don't Update

Check console logs for these issues:

1. **`API returned non-OK status: 401`** → Authentication failed
   - Make sure you're logged in
   - Check if session cookie is being sent
   
2. **`No price elements found`** → DOM structure changed
   - Check HTML for `id="archive-price-*"` elements
   - May need to inspect element IDs

3. **`No item in response`** → Archive item not found in database
   - Verify archive ID exists
   - Check database has data for this ID

4. **No console logs at all** → Script not executing
   - Check browser console for JavaScript errors
   - Verify page fully loaded
   - Try hard refresh: Ctrl+Shift+Del then F5

## Additional Notes

- Prices are formatted as Persian numerals with thousands separator (e.g., `۱,۲۳۴,۵۶۷`)
- API calls use POST to `/archive/api/archived-products/prices`
- Requires user authentication (same as viewing archive pages)
- Automatically runs on page load with 100ms delay for reliability
- Manual refresh available on item detail page
