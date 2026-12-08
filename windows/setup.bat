@echo off
setlocal
cd /d "%~dp0.."

if exist ".venv\Scripts\python.exe" goto install
py -3.11 -m venv .venv
if errorlevel 1 goto failed

:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" psychopy_task.py --check
if errorlevel 1 goto failed
echo.
echo Setup complete. Start windows\receiver.bat, then run psychopy_task.py in PsychoPy Coder.
echo See WINDOWS.md for PsychoPy and EEG setup.
pause
exit /b 0

:failed
echo.
echo Setup failed. Install Python 3.11 x64 with the Python launcher, then try again.
echo See the error above and WINDOWS.md.
pause
exit /b 1
