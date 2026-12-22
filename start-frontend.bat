@echo off
title Department of Meteorology - Aviation Weather Frontend (Port 5173)
cd /d "%~dp0frontend"

if not exist "node_modules" (
    echo [INFO] Installing frontend dependencies...
    call npm install
)

echo [OK] Starting Aviation Weather Operations Console on http://localhost:5173 ...
call npm run dev
pause
