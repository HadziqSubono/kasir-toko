#!/bin/sh
# Memasang Kasir Toko sebagai layanan: jalan otomatis saat komputer menyala,
# hidup lagi sendiri kalau berhenti. Cocok untuk mini PC / Raspberry Pi (Linux).
#   sudo sh pasang-linux.sh            pasang
#   sh pasang-linux.sh --cetak         hanya tampilkan isi layanan (tidak memasang)
set -e
APP="$(cd "$(dirname "$0")/.." && pwd)"
PY="$(command -v python3 || true)"
USER_NAME="${SUDO_USER:-$(id -un)}"
UNIT=/etc/systemd/system/kasir-toko.service

unit() {
cat <<UNITEOF
[Unit]
Description=Kasir Toko
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER_NAME
WorkingDirectory=$APP
ExecStart=$PY $APP/server.py --background --no-browser
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNITEOF
}

if [ "$1" = "--cetak" ]; then unit; exit 0; fi

if [ -z "$PY" ]; then
  echo "Python 3 belum terpasang. Pasang dulu, mis.: sudo apt install python3"
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then exec sudo sh "$0" "$@"; fi
if ! command -v systemctl >/dev/null 2>&1; then
  echo "Sistem ini tidak memakai systemd. Jalankan manual: python3 server.py"
  exit 1
fi

echo "Memasang layanan kasir-toko (pengguna: $USER_NAME, folder: $APP)..."
unit > "$UNIT"
systemctl daemon-reload
systemctl enable kasir-toko >/dev/null 2>&1
systemctl restart kasir-toko

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow 8000:8020/tcp >/dev/null
  ufw allow 8443:8463/tcp >/dev/null
  echo "Firewall (ufw): port aplikasi dibuka."
fi

sleep 3
if systemctl is-active --quiet kasir-toko; then
  echo
  echo "Selesai. Aplikasi berjalan dan akan hidup sendiri setiap komputer menyala."
  [ -f "$APP/data/alamat-akses.txt" ] && cat "$APP/data/alamat-akses.txt"
  echo
  echo "Perintah berguna:"
  echo "  sudo systemctl restart kasir-toko     mulai ulang (mis. setelah pembaruan)"
  echo "  sudo systemctl status kasir-toko      cek status"
  echo "  journalctl -u kasir-toko -n 50        lihat pesan terakhir"
else
  echo "Layanan belum aktif. Lihat penyebabnya: journalctl -u kasir-toko -n 50"
  exit 1
fi
