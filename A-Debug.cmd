@echo off
cd /d "%~dp0"
pythonw.exe desktop\diagnostics\center.py
if errorlevel 1 python.exe desktop\diagnostics\center.py
