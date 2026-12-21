@echo off
setlocal
title RECON AI + NetPulse Launcher

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

echo ============================================================
echo   RECON AI + NetPulse Group Chat - Single Laptop Launcher
echo ============================================================
echo.

REM 1. Start RECON AI (Port 8000) - creates .venv / installs deps on first run
echo [1/2] Starting RECON AI Backend + Dashboard on port 8000 ...
pushd "%ROOT_DIR%\RECON_AI"
call "Start.bat" --no-pause
set "RECON_RC=%errorlevel%"
popd
if not "%RECON_RC%"=="0" (
    echo [ERROR] RECON AI failed to start ^(exit code %RECON_RC%^).
    pause
    exit /b %RECON_RC%
)

REM 2. Start Full NetPulse Group Chat (Port 8080, streams telemetry to :8000)
echo.
echo [2/2] Starting NetPulse Group Chat on port 8100 ...
start "NetPulse Group Chat Launcher" /D "%ROOT_DIR%\chat room" cmd /k "Start.bat"

REM Open RECON AI Dashboard (NetPulse launcher opens its own tabs automatically)
start "" "http://localhost:8000"

echo.
echo ============================================================
echo   EVERYTHING IS LAUNCHING!
echo ============================================================
echo   RECON AI Dashboard  : http://localhost:8000
echo   RECON AI API Docs   : http://localhost:8000/docs
echo     Default logins    : admin / recon-admin-2026
echo                         operator / recon-operator-2026
echo                         viewer / recon-viewer-2026
echo.
echo   NetPulse Group Chat : http://localhost:8100
echo   NetPulse Admin      : http://localhost:8100/admin
echo   Public Mobile URL   : Check the 'NetPulse Group Chat Launcher' window
echo                         for the live https://*.trycloudflare.com QR code
echo.
echo   Telemetry Link      : NetPulse (:8100) --^> RECON AI (:8000) every 2s
echo   To stop everything  : Double-click StopAll.bat
echo ============================================================
echo.
pause
endlocal
