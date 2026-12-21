@echo off
setlocal
cd /d "%~dp0"
title NetPulse Group Chat Launcher

echo ============================================================
echo   NetPulse Group Chat - Automated Remote ^& LAN Launcher
echo ============================================================
echo Project Directory: %CD%
echo.

:: 1. Check Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)

:: 2. Rebuild virtual environment if copied from another PC (broken base Python path)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if errorlevel 1 (
        echo [SETUP] Existing .venv points to another PC's Python. Rebuilding .venv...
        rmdir /s /q ".venv"
    )
)

:: 3. Create Python virtual environment if missing
if not exist ".venv\Scripts\python.exe" (
    echo [SETUP] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo [SETUP] Installing Python requirements...
    ".venv\Scripts\python.exe" -m pip install --prefer-binary -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install Python requirements.
        pause
        exit /b 1
    )
) else (
    ".venv\Scripts\python.exe" -c "import fastapi, uvicorn, aiosqlite, qrcode, httpx" >nul 2>&1
    if errorlevel 1 (
        echo [SETUP] Installing missing Python requirements...
        ".venv\Scripts\python.exe" -m pip install --prefer-binary -r requirements.txt
        if errorlevel 1 (
            echo [ERROR] Failed to install Python requirements.
            pause
            exit /b 1
        )
    )
)

:: 3. Build frontend only if dist is missing
if not exist "frontend\dist\index.html" (
    where node >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Node.js is required to build the frontend bundle.
        echo Please install Node.js LTS from https://nodejs.org/
        pause
        exit /b 1
    )
    if not exist "frontend\node_modules" (
        echo [SETUP] Installing frontend dependencies...
        pushd frontend
        call npm install
        if errorlevel 1 (
            popd
            echo [ERROR] Failed to install frontend dependencies.
            pause
            exit /b 1
        )
        popd
    )
    echo [BUILD] Building frontend production bundle...
    pushd frontend
    call npm run build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    popd
)

:: 4. Ensure .env exists
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo [INFO] Created .env from .env.example.
    )
)

:: 5. Run unified single-window launcher (FastAPI + Cloudflare Quick Tunnel + QR Dashboard)
".venv\Scripts\python.exe" launcher.py
if errorlevel 1 (
    echo [ERROR] NetPulse Group Chat exited with code %errorlevel%.
    pause
)

endlocal
