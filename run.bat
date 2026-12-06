@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

echo.
echo ============================================
echo   A-share Broad Index Valuation Dashboard
echo ============================================
echo.
echo Starting local app, browser will open automatically.
echo Close this window to stop the app.
echo.

if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" app.py
) else (
  python app.py
)
if errorlevel 1 (
  echo.
  echo App exited with error. See log above.
  echo Tip: run setup.bat once to create .venv and install deps.
  pause
  exit /b 1
)
