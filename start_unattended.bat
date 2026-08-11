@echo off
setlocal EnableExtensions
chcp 65001 >nul
title TeableDB Report Automation (daily 08:40)
cd /d "%~dp0"

echo ============================================================
echo  TeableDB unattended report launcher
echo   - builds and starts the Rust MCP server (:8800)
echo   - server auto-wakes Flask (:8799) via supervisor
echo   - daily job: 08:40 ShadowBot default report -^> JZT JSON -^> DB -^> report -^> screenshot -^> DingTalk
echo   - keeps running until stopped; preserve the existing Windows power policy
echo ============================================================
echo.

rem ---- optional local env overrides --------------------------------
rem Create "env.local.bat" next to this script for local overrides.
rem Keep credentials out of git.
if exist "%~dp0env.local.bat" (
    echo Loading local env overrides: env.local.bat
    call "%~dp0env.local.bat"
    echo.
)

rem ---- 0. if MCP server is already running, do nothing --------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8800/health' -TimeoutSec 2 -UseBasicParsing; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
    echo MCP server is already running on http://127.0.0.1:8800
    powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8799/api/health' -TimeoutSec 2 -UseBasicParsing; if ($r.StatusCode -eq 200) { Write-Host 'Flask health: OK (200)' } else { Write-Host ('Flask health: HTTP ' + [int]$r.StatusCode) } } catch { Write-Host 'Flask health: unreachable' }"
    echo Nothing to start.
    exit /b 0
)

rem ---- 1. build Rust server (incremental, usually a few seconds) --
set "PATH=C:\Users\Administrator\w64devkit\bin;C:\Users\Administrator\.cargo\bin;%PATH%"
cd /d "%~dp0mcp-server"
echo [1/3] Building Rust MCP server...
cargo build
if errorlevel 1 (
    echo.
    echo [1/3] BUILD FAILED. Check this visible window for compiler output.
    exit /b 1
)
echo [1/3] Rust MCP server built OK.

rem ---- 2. do not mutate system-wide power policy -----------------
echo [2/3] Keeping the existing Windows power policy.
echo        Configure Windows to stay awake if this machine may sleep before 08:40.

rem ---- 3. start and restart the server without interactive pauses -
set "MCP_EXE=%~dp0mcp-server\target\debug\teable-mcp-server.exe"
set "MCP_CONSOLE_LOG=%~dp0data\logs\mcp_console.log"
if not exist "%~dp0data\logs" mkdir "%~dp0data\logs"
echo [3/3] Starting teable-mcp-server on http://127.0.0.1:8800/mcp
echo        Daily report is scheduled for 08:40 local time.
echo        This visible window mirrors Rust output to data\logs\mcp_console.log.
echo        Keep this window open for immediate errors and task progress.
if "%TEABLE_SKIP_SERVER%"=="1" (
    echo [TEST] TEABLE_SKIP_SERVER=1 set, server not started.
    echo        Use this only for script self-checks.
    exit /b 0
)
if not exist "%MCP_EXE%" (
    echo.
    echo [3/3] MCP server executable not found: %MCP_EXE%
    echo        Build output missing, please check mcp-server\target\debug.
    exit /b 1
)

:restart_server
powershell -NoProfile -Command "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); & '%MCP_EXE%' 2>&1 | Tee-Object -FilePath '%MCP_CONSOLE_LOG%' -Append"
echo MCP server exited with code %ERRORLEVEL%. Restarting in 10 seconds...
powershell -NoProfile -Command "Start-Sleep -Seconds 10"
goto restart_server
