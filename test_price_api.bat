REM Test script for archive prices API
REM This batch file tests if the API endpoint is working correctly
REM Run from command prompt: test_price_api.bat

@echo off
setlocal enabledelayedexpansion

echo ========================================
echo Testing Archive Prices API
echo ========================================
echo.

REM Check if curl is available
curl --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: curl not found. Please install curl or use browser DevTools.
    echo.
    echo Alternative: Use browser console to test:
    echo 1. Open http://127.0.0.1:5050/archive/group/pole
    echo 2. Press F12 to open DevTools Console
    echo 3. Paste this command:
    echo.
    echo fetch('/archive/api/archived-products/prices', {
    echo   method: 'POST',
    echo   headers: {'Content-Type': 'application/json'},
    echo   body: JSON.stringify({ids: ['1', '8']})
    echo }).then(r =^> r.json()).then(d =^> console.log(JSON.stringify(d, null, 2)))
    echo.
    pause
    exit /b 1
)

echo Testing API endpoint...
echo URL: http://127.0.0.1:5050/archive/api/archived-products/prices
echo Payload: {"ids": ["1", "8"]}
echo.

REM Make the curl request
curl -X POST http://127.0.0.1:5050/archive/api/archived-products/prices ^
  -H "Content-Type: application/json" ^
  -H "Accept: application/json" ^
  -d "{\"ids\": [\"1\", \"8\"]}" ^
  -v

echo.
echo.
echo If you see JSON response with "ok": true, the API is working!
echo If you see 401 error, you need to be logged in first.
echo.
pause
