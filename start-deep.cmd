@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please install the environment described in README.md first.
  pause
  exit /b 1
)
set MAOYU_MODEL_MODE=deep
echo Maoyu deep model mode: http://127.0.0.1:8000
echo Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause
