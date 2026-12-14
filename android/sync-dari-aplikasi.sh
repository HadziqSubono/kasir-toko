#!/bin/bash
# Salin berkas aplikasi Kasir Toko terbaru ke proyek Android ini.
# Pemakaian:  ./sync-dari-aplikasi.sh ../app
SRC="${1:-../app}"
set -e
for f in server.py lisensi.py nota.py ocr_topup.py aktivitas.py; do cp "$SRC/$f" app/src/main/python/; done
for f in index.html seed.json; do cp "$SRC/$f" app/src/main/assets/; done
echo "Selesai. Versi: $(grep -m1 '^APP_VERSION' app/src/main/python/server.py)"
