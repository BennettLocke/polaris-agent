@echo off
cd /d "%~dp0"
C:\Python314\python.exe -B probe_receiver.py
if errorlevel 1 pause
