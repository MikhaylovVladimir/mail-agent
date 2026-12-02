@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Не найден Python окружения агента: .venv\Scripts\python.exe
  echo Сначала запустите установку агента по инструкции полного комплекта.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 archive_cli.py
echo.
pause
