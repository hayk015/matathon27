@echo off
setlocal enabledelayedexpansion

REM ============================================================================
REM RECON AI - Location-Independent Startup Script (AI Server + Web Dashboard)
REM ============================================================================
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%"

echo ============================================================
echo   RECON AI - Intelligent Congestion Management Platform
echo   Project Directory: %PROJECT_DIR%
echo ============================================================

REM 1. Detect Python
set "PYTHON_CMD="
if exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    set "PYTHON_CMD=%PROJECT_DIR%\.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if !errorlevel! equ 0 (
        set "PYTHON_CMD=python"
    ) else (
        where py >nul 2>&1
        if !errorlevel! equ 0 (
            set "PYTHON_CMD=py -3"
        )
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python 3.10+ was not found on PATH or in .venv.
    echo         Please install Python 3.10+ and re-run Start.bat.
    pause
    exit /b 1
)

REM 2. Create virtual environment if missing
if not exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    echo [1/5] Creating Python virtual environment in .venv ...
    %PYTHON_CMD% -m venv "%PROJECT_DIR%\.venv"
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)
set "VENV_PY=%PROJECT_DIR%\.venv\Scripts\python.exe"

REM 3. Check & install Python dependencies if FastAPI is missing
echo [2/5] Verifying Python dependencies...
"%VENV_PY%" -c "import fastapi, uvicorn, sklearn, networkx, simpy, psutil" >nul 2>&1
if !errorlevel! neq 0 (
    echo       Installing packages from requirements.txt ...
    "%VENV_PY%" -m pip install -r "%PROJECT_DIR%\requirements.txt"
    if !errorlevel! neq 0 (
        echo [ERROR] pip install failed. Check internet connection or Python version.
        pause
        exit /b 1
    )
)

REM 4. Initialize SQLite database & baseline ML models
echo [3/5] Initializing database and verifying ML models...
"%VENV_PY%" -c "from backend.database.db import get_db; get_db(); from backend.prediction.congestion_model import get_congestion_predictor; get_congestion_predictor().ensure_models_ready(); from backend.anomaly_detection.isolation_forest import get_anomaly_detector; get_anomaly_detector().ensure_ready(); from backend.diagnosis.bottleneck_classifier import get_bottleneck_classifier; get_bottleneck_classifier().ensure_ready(); print('Database and ML models ready.')"
if !errorlevel! neq 0 (
    echo [ERROR] Failed to initialize database or ML models.
    pause
    exit /b 1
)

REM 5. Build or start frontend
echo [4/5] Preparing Web Dashboard...
set "FRONTEND_MODE=static"
if exist "%PROJECT_DIR%\frontend\package.json" (
    where npm >nul 2>&1
    if !errorlevel! equ 0 (
        if not exist "%PROJECT_DIR%\frontend\node_modules" (
            echo       Installing frontend npm packages...
            pushd "%PROJECT_DIR%\frontend"
            call npm install
            popd
        )
        if not exist "%PROJECT_DIR%\frontend\dist\index.html" (
            echo       Building production React bundle...
            pushd "%PROJECT_DIR%\frontend"
            call npm run build
            popd
        )
        if not exist "%PROJECT_DIR%\frontend\dist\index.html" (
            set "FRONTEND_MODE=dev"
        )
    ) else (
        echo [WARN] npm not found; relying on prebuilt frontend\dist if present.
    )
)

REM 6. Start RECON AI Backend Server
echo [5/5] Starting RECON AI Backend API on http://127.0.0.1:8000 ...
start "RECON AI Backend" /D "%PROJECT_DIR%" "%VENV_PY%" -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

REM Verify backend health
timeout /t 7 /nobreak >nul
"%VENV_PY%" -c "import httpx, sys; r=httpx.get('http://127.0.0.1:8000/api/health', timeout=5.0); sys.exit(0 if r.status_code==200 else 1)" >nul 2>&1
if !errorlevel! neq 0 (
    echo [WARN] Backend health probe did not respond within 4s; check the 'RECON AI Backend' window for logs.
) else (
    echo [OK] RECON AI Backend is healthy!
)

if "%FRONTEND_MODE%"=="dev" (
    echo Starting Vite Frontend dev server on http://localhost:5173 ...
    start "RECON AI Frontend" /D "%PROJECT_DIR%\frontend" cmd /c npm run dev
    echo.
    echo   Dashboard URL : http://localhost:5173
) else (
    echo.
    echo   Dashboard URL : http://localhost:8000
)
echo   API Docs URL  : http://localhost:8000/docs
echo   Agent Script  : StartAgent.bat --server http://^<AI_LAPTOP_IP^>:8000
echo ============================================================
if /i not "%~1"=="--no-pause" pause
