@echo off
title Cay Kon MiraiMind - by Dangdz
cd /d "%~dp0"
if exist "%~dp0CayKonMiraiMind.exe" (
    start "" "%~dp0CayKonMiraiMind.exe"
) else if exist "%~dp0OnyxBotChat.exe" (
    start "" "%~dp0OnyxBotChat.exe"
) else if exist "%~dp0TTMTool.exe" (
    start "" "%~dp0TTMTool.exe"
)
