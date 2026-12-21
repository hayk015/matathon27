@echo off
setlocal
REM ============================================================================
REM NetPulse Group Chat - Independent Experimental Client Launcher
REM Works even when RECON AI server is offline or disconnected.
REM Usage: StartNetPulseChat.bat [AI_SERVER_URL]
REM ============================================================================
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%"

set "VENV_PY=%PROJECT_DIR%\.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    set "VENV_PY=python"
)

set "AI_URL=%~1"
if "%AI_URL%"=="" set "AI_URL=http://127.0.0.1:8000"

echo Starting NetPulse Group Chat on http://localhost:8100 (AI telemetry target: %AI_URL%)
"%VENV_PY%" "%PROJECT_DIR%\monitoring_agent\netpulse_chat\server.py" --host 0.0.0.0 --port 8100 --ai-server "%AI_URL%"
if %errorlevel% neq 0 (
    echo [ERROR] NetPulse Group Chat exited with code %errorlevel%.
    pause
)
