param([Parameter(Mandatory = $true)][string]$AppDir)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'common.ps1')
Write-Host 'Mencopot pengaturan otomatis Kasir Toko (data toko TIDAK dihapus)...'
Stop-Kasir
Remove-Item -Path (Join-Path ([Environment]::GetFolderPath('Startup')) 'Kasir Toko (server).lnk') -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Kasir Toko.url') -ErrorAction SilentlyContinue
& netsh advfirewall firewall delete rule name="Kasir Toko" | Out-Null
Write-Host 'Selesai. Folder aplikasi dan folder data tetap ada.'
