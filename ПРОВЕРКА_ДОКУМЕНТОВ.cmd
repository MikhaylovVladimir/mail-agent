@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Не найден Python окружения агента.
  pause
  exit /b 1
)
set /p "model=Введите точное имя загруженной модели LM Studio: "
set /p "endpoint=Адрес LM Studio с /v1 (Enter: http://127.0.0.1:1234/v1): "
if not defined endpoint set "endpoint=http://127.0.0.1:1234/v1"
".venv\Scripts\python.exe" -X utf8 evaluate_documents.py --endpoint "%endpoint%" --model "%model%"
pause
