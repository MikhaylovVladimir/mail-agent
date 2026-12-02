@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment is missing. Run the normal setup first.
  pause
  exit /b 1
)
set "MAIL_AGENT_TEST_JOURNAL=1"
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
