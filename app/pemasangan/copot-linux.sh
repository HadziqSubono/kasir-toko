#!/bin/sh
# Mencopot layanan Kasir Toko. Folder aplikasi dan data TIDAK dihapus.
if [ "$(id -u)" -ne 0 ]; then exec sudo sh "$0" "$@"; fi
systemctl disable --now kasir-toko 2>/dev/null
rm -f /etc/systemd/system/kasir-toko.service
systemctl daemon-reload
echo "Layanan dicopot. Data toko tetap aman di folder data."
