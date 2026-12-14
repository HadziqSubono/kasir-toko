param([Parameter(Mandatory = $true)][string]$AppDir)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'common.ps1')
$AppDir = (Resolve-Path $AppDir).Path
$py = Find-Python
if (-not $py) { Write-Host 'Python tidak ditemukan. Jalankan 1-PASANG-WINDOWS.bat dulu.' -ForegroundColor Red; exit 1 }
Write-Host 'Menghentikan server...'
Stop-Kasir
Write-Host 'Menjalankan ulang...'
Start-Kasir $AppDir $py
if (Wait-Kasir 8000 120) { Write-Host 'Server berjalan lagi.' -ForegroundColor Green } else { Write-Host 'Server belum merespons. Lihat data\server.log' -ForegroundColor Red; exit 1 }
