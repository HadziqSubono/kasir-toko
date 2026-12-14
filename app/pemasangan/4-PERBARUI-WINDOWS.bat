@echo off
chcp 65001 >nul
title Perbarui Kasir Toko
if "%~1"=="" (
  echo Cara pakai: seret berkas ZIP versi baru ke ikon file ini.
  echo.
  pause
  exit /b
)
cd /d "%~dp0.."
where py >nul 2>nul && (py -3 perbarui.py "%~1") || (python perbarui.py "%~1")
echo.
echo Memulai ulang server...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0mulai-ulang.ps1" -AppDir "%~dp0.."
echo.
pause
