@echo off
setlocal

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
    if errorlevel 1 (
        echo.
        echo The app could not start from the existing virtual environment.
        echo If Python was moved or updated, recreate the environment:
        echo.
        echo   rmdir /s /q .venv
        echo   python -m venv .venv
        echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
        echo.
        pause
    )
    exit /b
)

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found on PATH.
    echo Install Python 3.10 or newer and check "Add python.exe to PATH".
    echo.
    pause
    exit /b 1
)

python -m venv .venv
if errorlevel 1 goto setup_failed

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto setup_failed

".venv\Scripts\python.exe" main.py
exit /b

:setup_failed
echo.
echo Setup failed. Check the error above, then try again.
pause
exit /b 1
