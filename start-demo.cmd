@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" goto missing_python
".venv\Scripts\python.exe" start_demo.py
set "launch_status=%errorlevel%"
if not "%launch_status%"=="0" pause
exit /b %launch_status%
:missing_python
echo README.md - .venv\Scripts\python.exe
pause
exit /b 1
