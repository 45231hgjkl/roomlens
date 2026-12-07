@echo off
cd /d "%~dp0"
set PORT=8770

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }" >nul 2>&1
if %errorlevel%==0 (
    echo.
    echo   RoomLens is already running, opening browser...
    echo.
    start "" http://127.0.0.1:%PORT%
    ping -n 2 127.0.0.1 >nul 2>&1
    exit /b 0
)

echo.
echo   Starting RoomLens WebUI ...
echo   URL: http://127.0.0.1:%PORT%
echo   Close this window to stop the server.
echo.

start "" http://127.0.0.1:%PORT%
python -m roomlens serve
pause
