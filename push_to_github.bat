@echo off
TITLE Push Code Len GitHub
COLOR 0B

echo ====================================================================
echo   DANG PUSH TOAN BO CODE LEN GITHUB: duongnguyenminhdai-ctrl/IOT
echo ====================================================================
echo.

cd /d "%~dp0"

echo Kiem tra trang thai Git...
git status

echo.
echo Dang thuc hien: git push -u origin main
echo (Neu co popup trinh duyet hien len, vui long dang nhap GitHub de xac thuc)
echo.

git push -u origin main

if %ERRORLEVEL% EQU 0 (
    echo.
    echo ====================================================================
    echo   PUSH CODE THANH CONG!
    echo   Xem repo tai: https://github.com/duongnguyenminhdai-ctrl/IOT
    echo ====================================================================
) else (
    echo.
    echo ====================================================================
    echo   CO LOI XAY RA KHI PUSH!
    echo   Vui long kiem tra quyen truy cap hoac Personal Access Token.
    echo ====================================================================
)

pause

