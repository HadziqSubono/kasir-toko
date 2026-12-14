# -*- coding: utf-8 -*-
"""Unduh pustaka animasi (GSAP, Lenis, Motion) ke folder vendor/ agar kasir tetap
beranimasi walau internet mati. Jalankan sekali: python ambil-pustaka.py  lalu mulai ulang kasir."""
import os
import sys
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DEST = os.path.join(BASE, "vendor")
FILES = {
    "gsap.min.js": "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js",
    "lenis.min.js": "https://cdn.jsdelivr.net/npm/lenis@1.1.13/dist/lenis.min.js",
    "motion.js": "https://cdn.jsdelivr.net/npm/motion@11.11.13/dist/motion.js",
}


def main():
    os.makedirs(DEST, exist_ok=True)
    gagal = 0
    for name, url in FILES.items():
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = r.read()
            if len(data) < 2000:
                raise ValueError("berkas terlalu kecil")
            with open(os.path.join(DEST, name), "wb") as f:
                f.write(data)
            print("OK   %-14s %6d KB" % (name, len(data) // 1024))
        except Exception as e:
            gagal += 1
            print("GAGAL %s: %s" % (name, e))
    if gagal:
        print("\nAda yang gagal. Periksa internet lalu jalankan lagi.")
        sys.exit(1)
    print("\nSelesai. Mulai ulang kasir agar efek aktif.")


if __name__ == "__main__":
    main()
