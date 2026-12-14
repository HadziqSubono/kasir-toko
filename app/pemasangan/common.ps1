# Fungsi bersama untuk skrip pemasangan Windows. Tidak dijalankan langsung.

function Try-Python($exe, $pre) {
    $c = Get-Command $exe -ErrorAction SilentlyContinue
    if (-not $c) { return $null }
    try {
        $out = & $c.Source @pre -c 'import sys;print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) {
            $p = [string]($out | Select-Object -Last 1)
            if ($p -and (Test-Path $p)) { return $p }
        }
    } catch { }
    return $null
}

function Find-Python {
    $p = Try-Python 'py' @('-3')
    if (-not $p) { $p = Try-Python 'python' @() }
    if (-not $p) {
        # Python yang baru dipasang belum masuk PATH sesi ini: cari di lokasi standar
        $dirs = @($env:ProgramFiles, $env:LOCALAPPDATA + '\Programs\Python')
        foreach ($d in $dirs) {
            if (-not $d -or -not (Test-Path $d)) { continue }
            $hit = Get-ChildItem -Path $d -Filter 'python.exe' -Recurse -Depth 2 -ErrorAction SilentlyContinue |
                   Where-Object { $_.FullName -match 'Python3' } | Sort-Object FullName -Descending | Select-Object -First 1
            if ($hit) { return $hit.FullName }
        }
    }
    return $p
}

function Get-PythonW($py) {
    $w = Join-Path (Split-Path $py) 'pythonw.exe'
    if (Test-Path $w) { return $w }
    return $py
}

function Stop-Kasir {
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -and $_.CommandLine -like '*server.py*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 800
}

function Write-Launcher($appDir, $py) {
    # Peluncur senyap: python.exe biasa (terbukti jalan) dengan jendela disembunyikan lewat wscript.
    $vbs = Join-Path $appDir 'pemasangan\kasir-senyap.vbs'
    $server = Join-Path $appDir 'server.py'
    $lines = @(
        'Set sh = CreateObject("WScript.Shell")',
        ('sh.CurrentDirectory = "{0}"' -f $appDir),
        ('sh.Run """{0}"" ""{1}"" --background", 0, False' -f $py, $server)
    )
    Set-Content -Path $vbs -Value $lines -Encoding ASCII
    return $vbs
}

function Start-Kasir($appDir, $py) {
    $vbs = Write-Launcher $appDir $py
    Start-Process -FilePath 'wscript.exe' -ArgumentList ('"{0}"' -f $vbs) -WorkingDirectory $appDir -WindowStyle Hidden
}

function Wait-Kasir($port, $seconds) {
    # Server pertama kali bisa lambat (antivirus memeriksa Python); tunggu cukup lama dan tunjukkan kemajuan.
    for ($i = 0; $i -lt $seconds; $i++) {
        try {
            $r = Invoke-WebRequest -Uri ('http://localhost:{0}/api/info' -f $port) -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { Write-Host ''; return $true }
        } catch { }
        if ($i % 5 -eq 4) { Write-Host -NoNewline '.' }
        Start-Sleep -Seconds 1
    }
    Write-Host ''
    return $false
}

function Open-Browser($url) {
    # Pemasang berjalan sebagai Administrator; explorer.exe membukanya di browser pengguna biasa.
    try { Start-Process -FilePath 'explorer.exe' -ArgumentList $url } catch { Start-Process $url }
}

function Get-LanIp {
    try {
        $ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
              Where-Object { $_.IPAddress -match '^(192\.168|10\.|172\.(1[6-9]|2[0-9]|3[01]))' -and $_.PrefixOrigin -ne 'WellKnown' } |
              Select-Object -First 1
        if ($ip) { return $ip.IPAddress }
    } catch { }
    return $null
}
