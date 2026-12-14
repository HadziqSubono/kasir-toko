@echo off
chcp 65001 >nul
title Copot pengaturan otomatis Kasir Toko
net session >nul 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0copot.ps1" -AppDir "%~dp0.."
echo.
pause
