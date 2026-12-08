@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo Mock Interview Coach Web Application
echo ========================================
echo.

REM ── 1. Ensure infrastructure is up (idempotent / best-effort) ──
echo [1] Ensuring infrastructure is up...
net start postgresql-x64-18 >nul 2>&1
powershell -NoProfile -Command "if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 6379 -InformationLevel Quiet -WarningAction SilentlyContinue)) { Start-Process -FilePath 'D:\Program Files (x86)\Redis\redis-server.exe' -ArgumentList '--bind 127.0.0.1 --port 6379' -WindowStyle Hidden }" >nul 2>&1

REM ── 2. Start backend with the venv interpreter (background window) ──
echo [2] Starting backend server...
start "Interview Backend" cmd /k "cd /d %~dp0backend && call .venv\Scripts\activate.bat && python main.py --host 0.0.0.0 --port 8000"

REM ── 3. Wait for backend /health (poll, NOT a fixed sleep) ──
echo [3] Waiting for backend /health ...
set /a tries=0
:waitloop
curl -s -o nul -w "%%{http_code}" http://127.0.0.1:8000/health 2>nul | findstr "200" >nul 2>&1
if not errorlevel 1 goto backend_up
set /a tries+=1
if %tries% geq 90 (
    echo   Backend not healthy after 180s, starting frontend anyway...
    goto start_frontend
)
timeout /t 2 /nobreak >nul
goto waitloop

:backend_up
echo   Backend is up.

REM ── 4. Start frontend dev server (port 3000, matches vite.config) ──
:start_frontend
echo [4] Starting frontend server...
start "Interview Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo ========================================
echo Servers are starting!
echo Backend:  http://127.0.0.1:8000  (health: /health)
echo Frontend: http://127.0.0.1:3000
echo ========================================
echo.
endlocal
pause
