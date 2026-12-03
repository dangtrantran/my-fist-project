@echo off
title Onyx Bot Chatter - MiraiMind
cd /d "%~dp0"

echo ===================================================
echo     ONYX BOT CHATTER - TIEU DIEM TUONG TAC BOT
echo ===================================================
echo Dang khoi dong cong cu va kiem tra backend...

tasklist /FI "IMAGENAME eq TTMTool.exe" 2>NUL | find /I /N "TTMTool.exe">NUL
if "%ERRORLEVEL%"=="1" (
    start "" "TTMTool.exe"
    timeout /t 3 /nobreak >nul
) else (
    timeout /t 1 /nobreak >nul
)

if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" (
    start "" "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --app=http://127.0.0.1:9999 --window-size=960,740
) else if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
    start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app=http://127.0.0.1:9999 --window-size=960,740
) else (
    start http://127.0.0.1:9999
)
