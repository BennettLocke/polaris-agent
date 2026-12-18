@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "UV=.tools\uv\bin\uv.exe"
if exist "%UV%" goto sync
where.exe uv.exe >nul 2>nul
if not errorlevel 1 (
    set "UV=uv.exe"
    goto sync
)
python -m pip install --disable-pip-version-check --only-binary=:all: --target .tools\uv uv==0.14.0
if errorlevel 1 exit /b 1
:sync
"%UV%" sync --locked %*
if errorlevel 1 exit /b 1
echo Ready. Run start.cmd to launch Polaris.
