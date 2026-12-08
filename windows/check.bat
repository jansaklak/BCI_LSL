@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
    echo Run windows\setup.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" psychopy_task.py --check
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto failed
echo Checks passed. Audio playback and live BioSemi still need a hardware check.
pause
exit /b 0

:failed
echo Check failed. See the error above.
pause
exit /b 1
