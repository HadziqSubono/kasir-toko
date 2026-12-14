@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Kasir Toko (jangan ditutup selama berjualan)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 server.py
  goto selesai
)
where python >nul 2>nul
if %errorlevel%==0 (
  python server.py
  goto selesai
)
echo.
echo Python belum terpasang di komputer ini.
echo Pasang Python dari python.org (centang "Add python.exe to PATH"), lalu jalankan file ini lagi.
echo Lihat langkah lengkap di BACA-SAYA.txt
:selesai
echo.
pause
