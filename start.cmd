@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
    call install.cmd
    if errorlevel 1 exit /b 1
)
echo Polaris simulation - Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m polaris %*
if errorlevel 1 pause
