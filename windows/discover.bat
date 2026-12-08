@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
    echo Run windows\setup.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" discover_streams.py
set "P300_EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %P300_EXIT_CODE%
