# Archive Price Refresh - Complete Testing Guide

## Summary of Changes

✅ **archive_group.html**: Removed silent IIFE, added `refreshArchiveGroupPrices()` with full logging
✅ **archive_item_detail.html**: Enhanced price refresh with comprehensive debugging
✅ **user/archive_routes.py**: No changes (API already working)

## Step-by-Step Testing

### Part 1: Check Archive Group Page

**Test Case 1.1: Page Load & Auto-Refresh**
1. Start server: `python app.py` (if not running)
2. Navigate to: `http://127.0.0.1:5050/archive/group/pole`
3. Open DevTools: Press **F5** key, then **F12**
4. Go to **Console** tab
5. Refresh page: Press **F5**
6. **Expected logs** (look in console):
   ```
   [ArchiveGroup] Page load, readyState: ...
   [ArchiveGroup] Calling refreshArchiveGroupPrices after 100ms delay
   [ArchiveGroup] Starting auto-refresh...
   [ArchiveGroup] Found X price elements
   [ArchiveGroup] Extracted IDs: [...]
   [ArchiveGroup] Calling API with IDs: [...]
   [ArchiveGroup] API response status: 200
   [ArchiveGroup] API data: {ok: true, items: [...]}
   [ArchiveGroup] Mapped ID ... => price ...
   [ArchiveGroup] Updating ID ...
   [ArchiveGroup] Auto-refresh completed successfully
   ```
7. **Expected result**: Prices displayed in Persian numerals (۱,۲۳۴,۵۶۷)
8. **Screenshot**: Document what the page shows

**Test Case 1.2: Verify Price Format**
1. Look at any price element on archive group page
2. Should be in Persian numerals with commas
3. Example: `۲,۵۰۰,۰۰۰` (not `2,500,000`)

---

### Part 2: Check Archive Item Detail Page

**Test Case 2.1: Page Load & Auto-Refresh**
1. Click on any archive item: `http://127.0.0.1:5050/archive/item/8` (or any ID)
2. Open DevTools: **F12** → **Console**
3. Refresh page: **F5**
4. **Expected logs**:
   ```
   [ArchiveDetail] Init: archiveId= 8 priceEl exists= true
   [ArchiveDetail] readyState= ...
   [ArchiveDetail] Calling refreshPrice after 100ms
   [ArchiveDetail] refreshPrice() called, archiveId= 8
   [ArchiveDetail] Fetching with payload: {ids: ["8"]}
   [ArchiveDetail] API response status: 200
   [ArchiveDetail] API data: {ok: true, items: [{id: 8, final_price: ..., total_weight_kg: ...}]}
   [ArchiveDetail] Fetched item: {...}
   [ArchiveDetail] Updating price to: ۲,۵۰۰,۰۰۰
   ```
5. **Expected result**: Final price updated in Persian numerals

**Test Case 2.2: Manual Refresh Button**
1. Look for "بروزرسانی قیمت" button near the price
2. Click the button
3. Should see spinner briefly
4. **Expected logs**:
   ```
   [ArchiveDetail] refreshPrice() called, archiveId= 8
   [ArchiveDetail] Fetching with payload: {ids: ["8"]}
   [ArchiveDetail] API response status: 200
   [ArchiveDetail] Updating price to: ۲,۵۰۰,۰۰۰
   ```
5. **Expected result**: Price refreshes without page reload

---

### Part 3: Verify API Endpoint

**Test Case 3.1: Direct API Test (Browser Console)**
1. On any archive page, open console (**F12**)
2. Paste this command:
   ```javascript
   fetch('/archive/api/archived-products/prices', {
     method: 'POST',
     headers: {'Content-Type': 'application/json'},
     body: JSON.stringify({ids: ['1', '8']})
   }).then(r => r.json()).then(d => console.log(JSON.stringify(d, null, 2)))
   ```
3. **Expected response**:
   ```json
   {
     "ok": true,
     "items": [
       {
         "id": 1,
         "final_price": 1500000.0,
         "total_weight_kg": 2.5
       },
       {
         "id": 8,
         "final_price": 2500000.0,
         "total_weight_kg": 3.0
       }
     ]
   }
   ```
4. **If error 401**: You're not logged in or session expired
5. **If not found**: API endpoint may have changed

**Test Case 3.2: API Test with cURL (Windows)**
1. Open Command Prompt
2. Run: `test_price_api.bat` (in project root)
3. Or manually:
   ```cmd
   curl -X POST http://127.0.0.1:5050/archive/api/archived-products/prices ^
     -H "Content-Type: application/json" ^
     -d "{\"ids\": [\"1\", \"8\"]}"
   ```
4. Should return same JSON as above

---

### Part 4: Integration Test (End-to-End)

**Test Case 4.1: Price Update Flow**
1. Make note of current prices on archive group page
   - Archive 1: X ریال
   - Archive 8: Y ریال
2. Go to admin panel and change one price
3. Return to archive group page (don't reload, just go back)
4. Refresh page: **F5**
5. **Expected**: New prices appear immediately
6. **Check console**: Should see API call and price update logs

**Test Case 4.2: Multiple Items**
1. Go to archive group page
2. Open console
3. Look at log: `[ArchiveGroup] Found X price elements`
4. Should show count of items on page
5. Look at log: `[ArchiveGroup] Extracted IDs: [...]`
6. Should show IDs matching visible items
7. All items should update simultaneously

---

## Troubleshooting Checklist

| Symptom | Cause | Solution |
|---------|-------|----------|
| No console logs at all | JavaScript blocked or page issue | Hard refresh (Ctrl+Shift+Del + F5) |
| Console empty but page loads | Logs happened before console opened | Refresh page with console open |
| API error 401 | Not authenticated | Log in to application first |
| API error 404 | Endpoint not found | Check if archive_routes.py was saved |
| Found 0 price elements | Wrong page or layout changed | Inspect HTML for element IDs |
| Prices still show old values | DOM didn't update | Check if price elements have correct IDs |
| Status 200 but no items returned | Archive ID doesn't exist | Verify archive item is in database |
| Button press does nothing | Button not wired | Check for JavaScript errors |
| Prices in English numerals | Formatting issue | Verify `.toLocaleString('fa-IR')` is used |

---

## Evidence to Collect

When reporting issues, please provide:

1. **Screenshot of console** showing:
   - All [ArchiveGroup] or [ArchiveDetail] logs
   - Any error messages
   - API response

2. **Network tab info**:
   - Open DevTools → Network tab
   - Refresh page
   - Look for `/archive/api/archived-products/prices` request
   - Check status code (should be 200)
   - Check response body

3. **Browser info**:
   - Browser type and version
   - Operating system
   - Locale/Language settings

4. **Steps to reproduce**:
   - Exact URL visited
   - Actions taken
   - Expected vs actual result

---

## Success Criteria

✅ Archive group page loads and logs show successful API call
✅ Prices display in Persian numerals  
✅ Archive item detail page loads and updates price
✅ Manual refresh button works on detail page
✅ Direct API call returns 200 with correct data
✅ Multiple items all update simultaneously
✅ Prices reflect current database values

---

## Files to Review

- [PRICE_REFRESH_FIX.md](PRICE_REFRESH_FIX.md) - Debugging guide
- [ARCHIVE_PRICE_REFRESH_COMPLETE.md](ARCHIVE_PRICE_REFRESH_COMPLETE.md) - Full technical details
- `templates/user/archive_group.html` - Lines 549-635
- `templates/user/archive_item_detail.html` - Lines 93-167
- `user/archive_routes.py` - Lines 831-862 (API endpoint)

---

## Next Steps if Everything Works

1. Clear browser cache (Ctrl+Shift+Del)
2. Test with different archive categories
3. Test with multiple users simultaneously
4. Verify prices update after admin changes
5. Consider removing console logs for production (optional)

## Next Steps if Issues Remain

1. Copy all console logs and error messages
2. Check server logs: `python app.py` output
3. Review Database records
4. Check network requests in DevTools
5. Contact development with collected evidence
