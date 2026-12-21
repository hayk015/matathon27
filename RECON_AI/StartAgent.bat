@echo off
setlocal
REM ============================================================================
REM RECON AI - Lightweight Monitoring Agent Launcher (For App Laptop / Server)
REM Usage: StartAgent.bat [AI_SERVER_URL] [CLIENT_ID]
REM ============================================================================
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%"

set "VENV_PY=%PROJECT_DIR%\.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    set "VENV_PY=python"
)

set "AI_URL=%~1"
set "CLIENT_ID=%~2"
if "%CLIENT_ID%"=="" set "CLIENT_ID=%COMPUTERNAME%-agent"

echo Starting RECON AI Lightweight Monitoring Agent (%CLIENT_ID%)...
if "%AI_URL%"=="" (
    echo Auto-discovering RECON AI server on LAN/Wi-Fi...
    "%VENV_PY%" "%PROJECT_DIR%\monitoring_agent\agent.py" --client-id "%CLIENT_ID%"
) else (
    echo Connecting to AI server: %AI_URL%
    "%VENV_PY%" "%PROJECT_DIR%\monitoring_agent\agent.py" --server "%AI_URL%" --client-id "%CLIENT_ID%"
)
if %errorlevel% neq 0 (
    echo [ERROR] Monitoring agent exited with code %errorlevel%.
    pause
)
