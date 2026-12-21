# Script gia lap ESP32 qua MQTT cho Thanh vien 3 test Dashboard & Backend
# Cach chay: PowerShell -> .\simulate_esp32.ps1

$mosquittoPub = "C:\Program Files\mosquitto\mosquitto_pub.exe"
if (-not (Test-Path $mosquittoPub)) {
    $mosquittoPub = "mosquitto_pub"
}

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  GIA LAP CAM BIEN ESP32 QUA MQTT (CHO THANH VIEN 3) " -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "1. Mo cua (home/sensor/door -> OPEN)"
Write-Host "2. Dong cua (home/sensor/door -> CLOSED)"
Write-Host "3. Co chuyen dong PIR (home/sensor/pir -> MOTION)"
Write-Host "4. PIR yen tinh (home/sensor/pir -> STILL)"
Write-Host "5. Bat bao dong thu cong (home/actuator/alarm -> ON)"
Write-Host "6. Tat bao dong (home/actuator/alarm -> OFF)"
Write-Host "7. Chuyen che do ARMED (home/system/mode -> ARMED)"
Write-Host "8. Chuyen che do DISARMED (home/system/mode -> DISARMED)"
Write-Host "0. Thoat"
Write-Host ""

while ($true) {
    $choice = Read-Host "Chon kịch ban test (0-8)"
    switch ($choice) {
        "1" { & $mosquittoPub -h localhost -t "home/sensor/door" -m "OPEN"; Write-Host "-> Da gui DOOR: OPEN" -ForegroundColor Red }
        "2" { & $mosquittoPub -h localhost -t "home/sensor/door" -m "CLOSED"; Write-Host "-> Da gui DOOR: CLOSED" -ForegroundColor Green }
        "3" { & $mosquittoPub -h localhost -t "home/sensor/pir" -m "MOTION"; Write-Host "-> Da gui PIR: MOTION" -ForegroundColor Yellow }
        "4" { & $mosquittoPub -h localhost -t "home/sensor/pir" -m "STILL"; Write-Host "-> Da gui PIR: STILL" -ForegroundColor Gray }
        "5" { & $mosquittoPub -h localhost -t "home/actuator/alarm" -m '{"alarm":"ON"}'; Write-Host "-> Da gui ALARM: ON" -ForegroundColor Red }
        "6" { & $mosquittoPub -h localhost -t "home/actuator/alarm" -m '{"alarm":"OFF"}'; Write-Host "-> Da gui ALARM: OFF" -ForegroundColor Green }
        "7" { & $mosquittoPub -h localhost -t "home/system/mode" -m "ARMED"; Write-Host "-> Da gui MODE: ARMED" -ForegroundColor Green }
        "8" { & $mosquittoPub -h localhost -t "home/system/mode" -m "DISARMED"; Write-Host "-> Da gui MODE: DISARMED" -ForegroundColor Gray }
        "0" { break }
        default { Write-Host "Lua chon khong hop le!" -ForegroundColor DarkYellow }
    }
    if ($choice -eq "0") { break }
}

