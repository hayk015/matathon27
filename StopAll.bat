@echo off
setlocal enabledelayedexpansion
set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

echo ============================================================
echo   Stopping RECON AI and NetPulse Group Chat...
echo ============================================================

REM 1. Kill processes listening on project ports (8000 = RECON AI, 8100 = NetPulse Chat)
for %%P in (8000 8100) do (
    for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R /C:":%%P .*LISTENING"') do (
        if not "%%A"=="0" (
            echo   Stopping PID %%A on port %%P ...
            taskkill /PID %%A /T /F >nul 2>&1
        )
    )
)

REM 2. Stop matching Python/launcher/agent/cloudflared processes from this project folder
powershell -NoProfile -Command "$root = [regex]::Escape('%ROOT_DIR%'); Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { ($_.Name -match '^(python|pythonw|uvicorn|cloudflared)\.exe$') -and ($_.CommandLine -and ($_.CommandLine -match $root -or $_.CommandLine -match 'backend\.main:app|backend\.app\.main:app|launcher\.py|monitoring_agent')) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

REM 3. Ensure cloudflared tunnel binary is stopped
taskkill /IM cloudflared.exe /F >nul 2>&1

REM 4. Close launcher CMD windows if still open
taskkill /FI "WINDOWTITLE eq NetPulse Group Chat Launcher*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq RECON AI Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq RECON AI + NetPulse Launcher*" /T /F >nul 2>&1

REM 5. Clean up temporary tunnel state files
if exist "%ROOT_DIR%\chat room\.tunnel_url" del /f /q "%ROOT_DIR%\chat room\.tunnel_url" >nul 2>&1
if exist "%ROOT_DIR%\chat room\.tunnel_status" del /f /q "%ROOT_DIR%\chat room\.tunnel_status" >nul 2>&1

timeout /t 1 /nobreak >nul

REM 6. Verify ports are actually free
echo.
set "STILL_RUNNING=0"
for %%P in (8000 8100) do (
    set "PORT_BUSY=0"
    for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R /C:":%%P .*LISTENING"') do (
        if not "%%A"=="0" set "PORT_BUSY=1"
    )
    if "!PORT_BUSY!"=="1" (
        echo   [WARN] Port %%P is still in use. Close any remaining terminal window or run as Administrator.
        set "STILL_RUNNING=1"
    ) else (
        echo   [OK] Port %%P stopped.
    )
)

echo.
if "!STILL_RUNNING!"=="0" (
    echo   All services stopped cleanly.
) else (
    echo   Some ports are still active; see warnings above.
)
echo ============================================================
pause
endlocal
