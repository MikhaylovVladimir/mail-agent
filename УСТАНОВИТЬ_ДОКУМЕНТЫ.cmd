@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Не найден Python окружения агента. Сначала запустите 01_INSTALL.cmd из полного комплекта.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m pip install --no-index --find-links "%~dp0..\wheelhouse" openpyxl==3.1.5
if errorlevel 1 echo Установка не завершилась. Проверьте, что два файла колёс скопированы в wheelhouse полного комплекта.
pause
