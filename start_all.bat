@echo off
TITLE He Thong IoT Giam Sat Cua & Bao Dong
COLOR 0A

cd /d "%~dp0"

echo ====================================================================
echo   KHOI DONG HE THONG IOT GIAM SAT CUA & HANH VI BAT THUONG (EDGE AI)
echo ====================================================================
echo.

:: 1. Kiem tra Mosquitto Service (tranh xung dot cong 1883 neu service da chay)
echo [1/3] Dang kiem tra Mosquitto MQTT Broker...
sc query mosquitto | findstr /I "RUNNING" >nul
if %ERRORLEVEL% EQU 0 (
    echo [OK] Mosquitto Windows Service dang chay san tren cong 1883 ^(LAN Mode^).
) else (
    if exist "C:\Program Files\mosquitto\mosquitto.exe" (
        start "Mosquitto MQTT Broker" cmd /k ""C:\Program Files\mosquitto\mosquitto.exe" -c "%~dp0mosquitto_lan.conf" -v"
    ) else (
        start "Mosquitto MQTT Broker" cmd /k "mosquitto -c "%~dp0mosquitto_lan.conf" -v || echo [!] Khong tim thay mosquitto."
    )
)

timeout /t 2 /nobreak >nul

:: 2. Khoi dong Backend FastAPI (uu tien Python 3.12 cho YOLOv8/OpenCV)
echo [2/3] Dang khoi dong Edge AI Backend (FastAPI + YOLOv8)...
start "FastAPI Edge Server" cmd /k "cd backend && (if not exist venv (py -3.12 -m venv venv && call venv\Scripts\activate && pip install -r requirements.txt) else (call venv\Scripts\activate)) && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"

timeout /t 3 /nobreak >nul

:: 3. Khoi dong Frontend Dashboard
echo [3/3] Dang khoi dong React Dashboard (Vite)...
start "Vite React Dashboard" cmd /k "cd dashboard && npm run dev"

echo.
echo ====================================================================
echo   HE THONG DA DUOC KHOI DONG HOAN TAT!
echo   - MQTT Broker: 0.0.0.0:1883 (LAN Open)
echo   - Backend API: http://localhost:8000
echo   - Dashboard:   http://localhost:5173
echo ====================================================================
pause
