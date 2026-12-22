@echo off
title Department of Meteorology - Aviation Weather Production Server (Port 8000)
cd /d "%~dp0"

echo ============================================================================
echo  Department of Meteorology, Sri Lanka
echo  Aviation Weather Automation ^& Briefing Console (Production Mode)
echo ============================================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating Python virtual environment...
    python -m venv .venv
    echo [INFO] Installing backend dependencies...
    .venv\Scripts\pip.exe install -r requirements.txt
)

if not exist "frontend\dist\index.html" (
    echo [INFO] Building Web ^& Desktop PWA Frontend bundle...
    cd frontend
    if not exist "node_modules" call npm install
    call npm run build
    cd ..
)

echo [OK] Starting Unified Production Server (API + Web/Desktop PWA)
echo      - Local Access  : http://localhost:8000
echo      - API Docs      : http://localhost:8000/docs
echo      - Install App   : Open in Chrome/Edge and click "Install App"
echo.
.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000
pause
