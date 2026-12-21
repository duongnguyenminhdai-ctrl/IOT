@echo off
TITLE He Thong IoT Giam Sat Cua & Bao Dong
COLOR 0A

echo ====================================================================
echo   KHOI DONG HE THONG GIAM SAT CUA & HANH VI BAT THUONG (CAMERA-ONLY)
echo ====================================================================
echo.

:: 1. Khoi dong Backend FastAPI
echo [1/2] Dang khoi dong Edge AI Backend (FastAPI + YOLOv8)...
start "FastAPI Edge Server" cmd /k "cd backend && (if not exist venv (py -3.13 -m venv venv && venv\Scripts\python.exe -m pip install -r requirements.txt)) && venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

timeout /t 3 /nobreak >nul

:: 2. Khoi dong Frontend Dashboard
echo [2/2] Dang khoi dong React Dashboard (Vite)...
start "Vite React Dashboard" cmd /k "cd dashboard && npm run dev"

echo.
echo ====================================================================
echo   HE THONG DA DUOC KHOI DONG HOAN TAT! (Che do Camera-only)
echo   - Backend API: http://localhost:8000
echo   - Dashboard:   http://localhost:5173
echo   - Luu y: Mosquitto MQTT da duoc bo qua vi khong su dung ESP32.
echo ====================================================================
pause

