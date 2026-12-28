@echo off
setlocal

set "MYSQL_BIN=C:\xampp\mysql\bin"
set "PROJECT_ROOT=%~dp0"
set "BACKEND_ROOT=%PROJECT_ROOT%smart-booking-system\backend"
set "FRONTEND_ROOT=%PROJECT_ROOT%smart-booking-system\frontend"

if not exist "%BACKEND_ROOT%\app\main.py" (
    echo Backend folder not found: "%BACKEND_ROOT%"
    pause
    exit /b 1
)

if not exist "%FRONTEND_ROOT%\node_modules\.bin\vite.cmd" (
    echo Frontend dependencies are missing.
    echo Run: cd "%FRONTEND_ROOT%" ^&^& npm.cmd install
    pause
    exit /b 1
)

"%MYSQL_BIN%\mysqladmin.exe" --host=127.0.0.1 --port=3306 --protocol=TCP -u root ping --silent
if errorlevel 1 (
    start "MariaDB" /D "C:\xampp" cmd /k "C:\xampp\mysql_start.bat"
    timeout /t 12 /nobreak >nul
)

start "Smart Booking Backend" /D "%BACKEND_ROOT%" cmd /k "python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 9000"
start "Smart Booking Frontend" /D "%FRONTEND_ROOT%" cmd /k "npm.cmd run dev -- --host 127.0.0.1 --port 5174 --strictPort"

timeout /t 5 /nobreak >nul
start "" "http://127.0.0.1:5174"
