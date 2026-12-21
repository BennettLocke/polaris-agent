@echo off
cd /d "%~dp0"
pythonw.exe -B -m desktop.lab21.center
if errorlevel 1 python.exe -B -m desktop.lab21.center
