# Kasir Toko

Aplikasi kasir (point of sale) untuk toko kelontong dan konter pulsa. Jalan **offline di komputer toko sendiri**, bisa dibuka dari HP lewat Wi-Fi yang sama, dan punya versi Android. Dibangun tanpa framework: server Python murni (hanya library standar), database SQLite, dan antarmuka satu berkas JavaScript.

*A offline-first point-of-sale app for small shops and phone-credit kiosks. Pure Python standard-library server, SQLite, a single-file vanilla JS UI, and an Android wrapper.*

![Kasir](docs/screenshots/01-kasir.png)

## Fitur

**Penjualan**
- Kasir cepat: pencarian, scan barcode, barang sering dibeli, keranjang, kembalian, penjualan tertahan
- Pembayaran tunai dan QRIS, nota yang bisa dicetak, riwayat transaksi, pembatalan dengan alasan
- Stok, harga modal dan harga jual, peringatan stok menipis, barang masuk, barang rusak

**Layanan konter**
- Buku pulsa, e-wallet, token listrik, dan transfer, dengan data pelanggan dan penentuan untung
- Isi otomatis dari screenshot (OCR)
- Tabel yang bisa diurutkan dan dicari

**Keuangan dan laporan**
- Laci uang, tutup kasir (shift), ringkasan harian, pinjaman
- Laporan bulanan, produk terlaris, stok dan belanja
- **Grafik tren penjualan** seluruh waktu (omzet atau untung, rentang 1M sampai Semua, tooltip per hari)

**Keamanan dan data**
- Peran pemilik, kasir, dan mitra, dengan PIN (PBKDF2) dan pembatasan percobaan masuk
- **Log aktivitas** dengan rantai hash SHA-256 untuk mendeteksi perubahan, dengan filter dan ekspor CSV
- **Cadangan harian otomatis** (30 harian dan 12 bulanan), pemeriksaan integritas, dan pemulihan dengan PIN pemilik
- Sistem lisensi dengan tanda tangan RSA (hanya kunci publik di repositori)

**Tampilan**
- 6 tema bawaan (3 gelap, 3 terang) dan **tema kustom** dengan pemeriksaan kontras WCAG
- Impor palet dari Color Hunt, Realtime Colors, atau daftar kode hex
- Urutan menu bisa diatur, responsif untuk HP dan tablet

## Tangkapan layar

| | |
|---|---|
| ![Tren](docs/screenshots/02-tren-penjualan.png) | ![Laporan](docs/screenshots/03-laporan-bulanan.png) |
| ![Log](docs/screenshots/04-log-aktivitas.png) | ![Riwayat](docs/screenshots/05-riwayat.png) |
| ![Tema](docs/screenshots/06-pengaturan-tema.png) | ![Krem](docs/screenshots/07-tema-terang-krem.png) |
| ![Hitam](docs/screenshots/08-tema-hitam-pekat.png) | ![HP](docs/screenshots/09-hp-kasir.png) |

Data pada tangkapan layar adalah data contoh buatan, bukan data toko sungguhan.

## Teknologi

- **Server:** Python 3, hanya library standar (`http.server`, `sqlite3`), sekitar 4.100 baris
- **Antarmuka:** satu `index.html` JavaScript murni, sekitar 5.500 baris, grafik SVG tanpa library
- **Android:** pembungkus [Chaquopy](https://chaquo.com/chaquopy/) yang menjalankan server yang sama di dalam aplikasi
- **Tes:** 10 rangkaian tes API dan serangkaian uji tampilan dengan Playwright

## Menjalankan

Butuh Python 3 saja, tanpa pasang library apa pun.

```bash
cd app
python3 server.py          # lalu buka http://localhost:8000
```

Windows: klik dua kali `app/start-windows.bat`. Saat pertama dibuka, aplikasi meminta pembuatan akun pemilik. Panduan lengkap ada di `app/BACA-SAYA.txt`.

## Tes

```bash
cd app
python3 tests/jalankan-tes.py
```

## Struktur

```
app/        server.py, index.html, modul log aktivitas, lisensi, nota, OCR, tes
android/    proyek Android (Chaquopy), sinkron lewat sync-dari-aplikasi.sh
docs/       tangkapan layar dan laporan audit keamanan
```

## Audit

`docs/LAPORAN-AUDIT.md` memuat hasil audit keamanan dan perbaikannya per versi, termasuk risiko yang sengaja diterima.

## Lisensi

Kode dipublikasikan untuk dilihat sebagai portofolio. Lihat [LICENSE](LICENSE). Hubungi pemilik untuk izin pemakaian.
