@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Install Python 3.10-3.12 and add it to PATH.
  pause
  exit /b 1
)

echo [1/2] Installing Python dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Dependency installation failed.
  pause
  exit /b 1
)

echo [2/2] Starting 复刻NanoBanana3核心功能工作台 at http://127.0.0.1:8266
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8266"
python run.py
pause
