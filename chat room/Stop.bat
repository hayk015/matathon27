@echo off
setlocal enabledelayedexpansion
set "CHAT_DIR=%~dp0"
if "%CHAT_DIR:~-1%"=="\" set "CHAT_DIR=%CHAT_DIR:~0,-1%"
cd /d "%CHAT_DIR%"

REM Read PORT from .env (default 8100)
set "CHAT_PORT=8100"
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%K in (".env") do (
        if /i "%%K"=="PORT" set "CHAT_PORT=%%L"
    )
)

echo ============================================================
echo   Stopping NetPulse Group Chat ^(Port %CHAT_PORT%^) and Tunnel...
echo ============================================================

REM 1. Kill process tree listening on the configured chat port
for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R /C:":%CHAT_PORT% .*LISTENING"') do (
    if not "%%A"=="0" (
        echo   Stopping PID %%A on port %CHAT_PORT% ...
        taskkill /PID %%A /T /F >nul 2>&1
    )
)

REM 2. Stop matching launcher/uvicorn/cloudflared processes from this folder
powershell -NoProfile -Command "$root = [regex]::Escape('%CHAT_DIR%'); Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { ($_.Name -match '^(python|pythonw|uvicorn|cloudflared)\.exe$') -and ($_.CommandLine -and ($_.CommandLine -match $root -or $_.CommandLine -match 'backend\.app\.main:app|launcher\.py')) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

REM 3. Stop cloudflared and launcher window
taskkill /IM cloudflared.exe /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq NetPulse Group Chat Launcher*" /T /F >nul 2>&1

REM 4. Remove temporary tunnel state files
if exist ".tunnel_url" del /f /q ".tunnel_url" >nul 2>&1
if exist ".tunnel_status" del /f /q ".tunnel_status" >nul 2>&1

timeout /t 1 /nobreak >nul

REM 5. Verify port is free
set "PORT_BUSY=0"
for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R /C:":%CHAT_PORT% .*LISTENING"') do (
    if not "%%A"=="0" set "PORT_BUSY=1"
)
echo.
if "!PORT_BUSY!"=="1" (
    echo   [WARN] Port %CHAT_PORT% is still in use. Try running Stop.bat as Administrator.
) else (
    echo   [OK] NetPulse Group Chat stopped cleanly ^(port %CHAT_PORT% free^).
)
echo ============================================================
pause
endlocal
