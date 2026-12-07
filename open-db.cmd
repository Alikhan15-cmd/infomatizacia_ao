@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if not exist ".venv\Scripts\python.exe" goto missing_python
".venv\Scripts\python.exe" open_db.py
set "open_status=%errorlevel%"
pause
exit /b %open_status%
:missing_python
echo Не найден Python проекта. Сначала подготовьте запуск по README.md.
pause
exit /b 1
