@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment is missing. Run the normal setup first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" quality_gmail_session.py
pause
