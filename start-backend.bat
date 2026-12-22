@echo off
title Department of Meteorology - Aviation Weather Backend (Port 8000)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating Python virtual environment...
    python -m venv .venv
    echo [INFO] Installing backend dependencies...
    .venv\Scripts\pip.exe install -r requirements.txt
)

echo [OK] Starting Department of Meteorology Aviation Weather API on http://localhost:8000 ...
.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000 --reload
pause
