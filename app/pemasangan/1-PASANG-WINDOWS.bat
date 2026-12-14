@echo off
chcp 65001 >nul
title Pasang Kasir Toko
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Meminta izin Administrator. Pilih "Yes" pada jendela yang muncul...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pasang.ps1" -AppDir "%~dp0.."
echo.
pause
