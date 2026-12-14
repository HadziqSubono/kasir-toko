param([Parameter(Mandatory = $true)][string]$AppDir)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'common.ps1')
$AppDir = (Resolve-Path $AppDir).Path
$port = 8000

function Say($t) { Write-Host $t }
function Ok($t) { Write-Host ('  [OK] ' + $t) -ForegroundColor Green }
function Warn($t) { Write-Host ('  [!]  ' + $t) -ForegroundColor Yellow }

Say ''
Say '=============================================='
Say '  PASANG KASIR TOKO'
Say '=============================================='
Say ('Folder aplikasi: ' + $AppDir)
Say ''

# 1. Python
Say '1. Memeriksa Python...'
$py = Find-Python
if (-not $py) {
    Warn 'Python belum terpasang.'
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say '   Mencoba memasang Python otomatis (perlu internet, sekitar 1-3 menit)...'
        & winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements --silent
        $py = Find-Python
    }
}
if (-not $py) {
    Write-Host ''
    Write-Host 'Python tidak bisa dipasang otomatis.' -ForegroundColor Red
    Write-Host 'Pasang manual: buka https://www.python.org/downloads/ , unduh Python 3, jalankan,'
    Write-Host 'CENTANG "Add python.exe to PATH", lalu jalankan file PASANG ini sekali lagi.'
    exit 1
}
Ok ('Python ditemukan: ' + $py)

# 2. Hentikan server lama bila ada
Stop-Kasir

# 3. Jalan otomatis saat Windows dibuka
Say '2. Mengatur agar jalan otomatis saat komputer menyala...'
try {
    $startup = [Environment]::GetFolderPath('Startup')
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $startup 'Kasir Toko (server).lnk'))
    $vbs = Write-Launcher $AppDir $py
    $lnk.TargetPath = (Join-Path $env:windir 'System32\wscript.exe')
    $lnk.Arguments = ('"{0}"' -f $vbs)
    $lnk.WorkingDirectory = $AppDir
    $lnk.WindowStyle = 7
    $lnk.Description = 'Server Kasir Toko'
    $lnk.Save()
    Ok 'Server akan jalan sendiri (tanpa jendela) setiap Windows dibuka.'
} catch { Warn ('Gagal membuat jalan otomatis: ' + $_.Exception.Message) }

# 4. Firewall supaya HP bisa terhubung
Say '3. Membuka akses untuk HP di jaringan toko (firewall)...'
try {
    & netsh advfirewall firewall delete rule name="Kasir Toko" | Out-Null
    & netsh advfirewall firewall add rule name="Kasir Toko" dir=in action=allow protocol=TCP localport="8000-8020,8443-8463" profile=private,domain | Out-Null
    Ok 'Akses jaringan pribadi (Wi-Fi toko) dibuka.'
    Warn 'Pastikan Wi-Fi toko di Windows bertipe "Private" (Settings > Network > Wi-Fi > properti).'
} catch { Warn ('Gagal mengatur firewall: ' + $_.Exception.Message) }

# 5. Cegah komputer tidur
Say '4. Mengatur komputer agar tidak tidur saat dicolok listrik...'
try {
    & powercfg /change standby-timeout-ac 0 | Out-Null
    & powercfg /change hibernate-timeout-ac 0 | Out-Null
    Ok 'Komputer tidak akan tidur/hibernasi saat memakai listrik (layar boleh mati).'
} catch { Warn 'Gagal mengatur daya. Atur manual: Settings > System > Power > Sleep = Never.' }

# 6. Pintasan di desktop
Say '5. Membuat pintasan di Desktop...'
try {
    $desk = [Environment]::GetFolderPath('Desktop')
    $url = "[InternetShortcut]`r`nURL=http://localhost:$port`r`n"
    Set-Content -Path (Join-Path $desk 'Kasir Toko.url') -Value $url -Encoding ASCII
    Ok 'Pintasan "Kasir Toko" dibuat di Desktop.'
} catch { Warn 'Gagal membuat pintasan Desktop.' }

# 7. Jalankan sekarang
Say '6. Menjalankan aplikasi (pertama kali bisa sampai 1-2 menit, mohon tunggu)...'
Start-Kasir $AppDir $py
if (Wait-Kasir $port 120) {
    Ok 'Aplikasi berjalan.'
    $ip = Get-LanIp
    Say ''
    Say '=============================================='
    Say '  SELESAI'
    Say '=============================================='
    Say ('  Di komputer ini : http://localhost:' + $port)
    if ($ip) { Say ('  Dari HP         : http://' + $ip + ':' + $port + '   (satu Wi-Fi)') }
    Say '  Alamat juga tersimpan di data\alamat-akses.txt'
    Say ''
    Say '  Langkah penting berikutnya (lihat PANDUAN-PEMASANGAN.html):'
    Say '   - atur IP tetap di router untuk komputer ini'
    Say '   - atur Windows masuk otomatis dan BIOS "Power On after AC loss"'
    Open-Browser ('http://localhost:' + $port)
} else {
    Write-Host ''
    Write-Host 'Aplikasi belum merespons dalam 2 menit. Coba buka http://localhost:$port sebentar lagi (mungkin hanya lambat). Bila tetap gagal, lihat data\server.log atau jalankan start-windows.bat untuk melihat pesan kesalahan.' -ForegroundColor Red
    exit 1
}
