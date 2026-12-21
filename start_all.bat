@echo off
setlocal
TITLE He Thong IoT Giam Sat Cua ^& Bao Dong
COLOR 0A

cd /d "%~dp0"

echo ====================================================================
echo   KHOI DONG HE THONG IOT GIAM SAT CUA ^& HANH VI BAT THUONG (EDGE AI)
echo ====================================================================
echo.

pushd backend
if not exist venv\Scripts\python.exe (
    py -3.12 -m venv venv || py -3.13 -m venv venv || exit /b 1
    venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
)
set "SOURCE_MODE="
for /f "delims=" %%M in ('venv\Scripts\python.exe -c "from app.config import settings; print(settings.IOT_SOURCE)"') do set "SOURCE_MODE=%%M"
popd
if not defined SOURCE_MODE exit /b 1
if /i not "%SOURCE_MODE%"=="mqtt_hardware" (
    echo [1/3] Bo qua Mosquitto so voi cau hinh IOT_SOURCE=%SOURCE_MODE%.
    goto backend_start
)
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

:backend_start
echo [2/3] Dang khoi dong Edge AI Backend (FastAPI + YOLOv8)...
start "FastAPI Edge Server" cmd /k "cd backend && venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

timeout /t 3 /nobreak >nul

:: 3. Khoi dong Frontend Dashboard
echo [3/3] Dang khoi dong React Dashboard (Vite)...
start "Vite React Dashboard" cmd /k "cd dashboard && npm run dev"

echo.
echo ====================================================================
echo   HE THONG DA DUOC KHOI DONG HOAN TAT!
echo   - IOT_SOURCE: %SOURCE_MODE%
echo   - Backend API: http://localhost:8000
echo   - Dashboard:   http://localhost:5173
echo ====================================================================
pause
