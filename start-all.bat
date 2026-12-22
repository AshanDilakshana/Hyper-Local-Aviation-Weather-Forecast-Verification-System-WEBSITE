@echo off
title Department of Meteorology - Aviation Weather Automation System
cd /d "%~dp0"

echo ============================================================================
echo  Department of Meteorology, Sri Lanka
echo  Aviation Weather Automation ^& Forecast Verification System (VCBI)
echo ============================================================================
echo.

start "MET Backend API (Port 8000)" cmd /k "%~dp0start-backend.bat"
timeout /t 3 /nobreak > nul
start "MET Frontend Console (Port 5173)" cmd /k "%~dp0start-frontend.bat"

echo [OK] Both services are launching:
echo      - Backend API & Swagger Docs : http://localhost:8000/docs
echo      - Web Operations Console     : http://localhost:5173
echo.
pause
