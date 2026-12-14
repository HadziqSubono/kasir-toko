#!/bin/sh
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  python3 server.py
else
  echo "Python 3 belum terpasang. Pasang dulu, lalu jalankan ulang."
fi
