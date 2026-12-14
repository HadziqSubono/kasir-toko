#!/usr/bin/env python3
"""Perbarui Kasir Toko ke versi baru TANPA menyentuh data toko.

Cara pakai (di komputer kasir/server):
    python perbarui.py  kasir-toko-lokal.zip        pasang versi dari ZIP baru
    python perbarui.py  --kembalikan                kembali ke versi sebelumnya

Yang dilakukan:
  1. Memeriksa isi ZIP (harus berisi server.py dan index.html).
  2. Menyalin database ke data/cadangan/ (nama "sebelum-update").
  3. Menyimpan file aplikasi lama ke data/versi-sebelumnya/.
  4. Menimpa file aplikasi dengan yang baru. Folder data dan seed.json TIDAK disentuh.
Setelah selesai, mulai ulang server (Windows: 2-MULAI-ULANG-WINDOWS.bat,
Linux: sudo systemctl restart kasir-toko).
"""
import os
import re
import shutil
import sqlite3
import sys
import time
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
SNAP = os.path.join(DATA, "versi-sebelumnya")
APP_FILES_TOP = ("server.py", "index.html", "perbarui.py", "ocr_topup.py", "lisensi.py", "nota.py",
                 "BACA-SAYA.txt", "CATATAN-VERSI.txt", "PANDUAN-PEMASANGAN.html",
                 "start-windows.bat", "start-mac-linux.sh", "ambil-pustaka.py", "aktivitas.py")
APP_DIRS = ("pemasangan",)


def version_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', f.read())
            return m.group(1) if m else "lama"
    except OSError:
        return "tidak ada"


def backup_db():
    src_path = os.path.join(DATA, "toko.db")
    if not os.path.exists(src_path):
        return None
    os.makedirs(os.path.join(DATA, "cadangan"), exist_ok=True)
    dst_path = os.path.join(DATA, "cadangan", "toko-sebelum-update-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
    src = sqlite3.connect(src_path)
    dst = sqlite3.connect(dst_path)
    src.backup(dst)
    dst.close()
    src.close()
    return dst_path


def snapshot():
    name = "%s_%s" % (version_of(os.path.join(BASE, "server.py")), time.strftime("%Y%m%d-%H%M%S"))
    dest = os.path.join(SNAP, name)
    os.makedirs(dest, exist_ok=True)
    for f in APP_FILES_TOP:
        p = os.path.join(BASE, f)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(dest, f))
    for d in APP_DIRS:
        p = os.path.join(BASE, d)
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(dest, d))
    olds = sorted(os.listdir(SNAP))
    for old in olds[:-5]:
        shutil.rmtree(os.path.join(SNAP, old), ignore_errors=True)
    return dest


def safe_members(z):
    out = []
    for info in z.infolist():
        n = info.filename.replace("\\", "/")
        if info.is_dir() or n.startswith("/") or ".." in n.split("/"):
            continue
        top = n.split("/")[0]
        if top == "data":
            continue                      # data toko tidak pernah ditimpa
        if "/" not in n and n not in APP_FILES_TOP:
            continue                      # hanya berkas aplikasi yang dikenal
        if "/" in n and top not in APP_DIRS:
            continue
        out.append((info, n))
    return out


def install_from_zip(path):
    if not os.path.isfile(path):
        sys.exit("Berkas tidak ditemukan: " + path)
    with zipfile.ZipFile(path) as z:
        members = safe_members(z)
        names = {n for _, n in members}
        if "server.py" not in names or "index.html" not in names:
            sys.exit("ZIP ini bukan paket Kasir Toko (server.py/index.html tidak ada).")
        new_ver = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', z.read("server.py").decode("utf-8", "replace"))
        new_ver = new_ver.group(1) if new_ver else "lama"
        old_ver = version_of(os.path.join(BASE, "server.py"))
        print("Versi terpasang : %s" % old_ver)
        print("Versi di ZIP    : %s" % new_ver)
        db = backup_db()
        if db:
            print("Cadangan data   : %s" % db)
        snap = snapshot()
        print("Versi lama disimpan di: %s" % snap)
        for info, n in members:
            dest = os.path.join(BASE, *n.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(info) as s, open(dest, "wb") as d:
                shutil.copyfileobj(s, d)
        print("\nSelesai: %d berkas diperbarui. Data toko tidak disentuh." % len(members))
        print("Langkah terakhir: MULAI ULANG server agar versi baru aktif.")


def rollback():
    if not os.path.isdir(SNAP) or not os.listdir(SNAP):
        sys.exit("Tidak ada versi sebelumnya yang tersimpan.")
    last = sorted(os.listdir(SNAP))[-1]
    src = os.path.join(SNAP, last)
    print("Mengembalikan ke: %s" % last)
    snapshot()
    for f in os.listdir(src):
        p = os.path.join(src, f)
        dest = os.path.join(BASE, f)
        if os.path.isdir(p):
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(p, dest)
        else:
            shutil.copy2(p, dest)
    print("Selesai. Mulai ulang server agar berlaku.")
    print("Catatan: jika versi baru sempat mengubah struktur data, pulihkan juga")
    print("data/cadangan/toko-sebelum-update-*.db (ganti data/toko.db saat server mati).")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
    elif args[0] == "--kembalikan":
        rollback()
    else:
        install_from_zip(args[0])
