@echo off
setlocal EnableExtensions

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Setup] Creating Python virtual environment in .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment. Ensure Python 3.11+ is on PATH.
        pause
        exit /b 1
    )
    echo [Setup] Installing runtime dependencies from requirements.txt ...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

if not exist "assets\app_icon.ico" (
    echo [Setup] Generating application icon ...
    ".venv\Scripts\python.exe" scripts\generate_icon.py
)

echo [Launch] Starting Personal Offline Double-Entry Accounting Studio ...
".venv\Scripts\python.exe" -m src.main
endlocal
