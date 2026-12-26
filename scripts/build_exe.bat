@echo off
setlocal EnableExtensions

cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found. Create it and install requirements first.
    exit /b 1
)

call ".venv\Scripts\activate.bat"

echo [1/4] Running automated unit test suite (pytest)...
".venv\Scripts\python.exe" -m pytest -v
if errorlevel 1 (
    echo [ERROR] Unit tests failed. Aborting executable build.
    exit /b 1
)

echo [2/4] Ensuring multi-resolution Windows icon exists...
".venv\Scripts\python.exe" scripts\generate_icon.py
if errorlevel 1 (
    echo [ERROR] Icon generation failed.
    exit /b 1
)

echo [3/4] Building standalone Windows executable via PyInstaller...
".venv\Scripts\pyinstaller.exe" --clean --noconfirm build_windows.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

echo [4/4] Verifying standalone executable output...
if not exist "dist\PersonalOfflineAccounting.exe" (
    echo [ERROR] Expected dist\PersonalOfflineAccounting.exe was not found!
    exit /b 1
)

echo [SUCCESS] Built dist\PersonalOfflineAccounting.exe successfully.
endlocal
exit /b 0
