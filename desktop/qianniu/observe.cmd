@echo off
setlocal
cd /d "%~dp0"
if not exist config.json (
    echo Copy config.example.json to config.json and edit the allowlist first.
    exit /b 1
)
python -I -B -X utf8 observe.py Observer.exe config.json %*
exit /b %errorlevel%
