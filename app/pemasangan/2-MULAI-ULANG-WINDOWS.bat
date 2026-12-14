@echo off
chcp 65001 >nul
title Mulai ulang Kasir Toko
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0mulai-ulang.ps1" -AppDir "%~dp0.."
echo.
pause
