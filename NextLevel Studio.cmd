@echo off
cd /d "%~dp0"
python -B -m studio --open
if errorlevel 1 pause
