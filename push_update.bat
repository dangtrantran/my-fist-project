@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === DAY BAN UPDATE LEN GITHUB (Cay Kon MiraiMind - by Dangdz) ===
git add .
git status -s
set /p msg="Nhap ghi chu update (Enter = Update Cay Kon MiraiMind): "
if "%msg%"=="" set msg=Update Cay Kon MiraiMind
git commit -m "%msg%"
git push -u origin main
pause
