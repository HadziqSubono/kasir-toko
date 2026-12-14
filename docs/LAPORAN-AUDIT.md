# Laporan Audit: Kasir Toko v2.12.0

Tanggal: 9 Desember 2026. Audit dilakukan pada salinan aplikasi dengan data uji terpisah (port 8320). Project dan data toko asli tidak disentuh. Tidak ada kode yang diubah.

## 1. Ringkasan eksekutif

Aplikasi ini aman dipakai untuk uang sungguhan di satu laptop toko, dengan catatan. Perhitungan uang akurat: 400 transaksi acak (termasuk promo dan barang gratis) tidak menghasilkan selisih satu rupiah pun, stok dan laci cocok, dan siklus cadangan lalu pulihkan mengembalikan semua data. Hak akses per peran juga rapi: kasir dan mitra ditolak di semua halaman khusus pemilik, dan tidak ditemukan celah injeksi SQL maupun XSS.

Tiga risiko terbesar:
1. Server terbuka ke seluruh Wi-Fi lewat HTTP polos. PIN dan token sesi bisa disadap orang di jaringan yang sama.
2. Harga modal semua barang dikirim ke akun kasir (dan mitra), padahal seharusnya disembunyikan.
3. Tutup kasir salah menghitung: pinjaman kas dibebankan ke semua kasir, dan penjualan QRIS tidak bisa diverifikasi sehingga uang tunai bisa dikantongi tanpa selisih.

Tidak ada temuan tingkat Kritis. Kategori Kritis hanya untuk kehilangan data, selisih uang yang terbukti merugikan tanpa jejak, atau eksekusi kode. Temuan B-02 (QRIS) paling mendekati.

## 2. Peta aplikasi singkat

- Server: `server.py` (3.600 baris, Python stdlib, SQLite WAL, foreign key aktif). Satu fungsi `_api` berisi sekitar 68 rute.
- Klien: `index.html` (5.000 baris, satu IIFE).
- Modul: `nota.py` (barang masuk dari xlsx/foto), `ocr_topup.py` (OCR), `lisensi.py`, `perbarui.py`, folder `pemasangan/`.
- Tabel: products, product_units, product_photos, sales, sale_items, drawer, drawer_log, shifts, loans, cash_entries, assets, damages, purchases, purchase_items, month_close, customers, svc_log, biz_cash, users, sessions, held, settings.
- Alur uang: penjualan (tunai/QRIS) lalu laci (lembar uang) lalu Tutup kasir. Buku pulsa & token (svc_log, biz_cash) terpisah dari kas toko.
- Peran: owner, kasir, mitra. Sesi lewat header X-Session, berlaku 14 jam sejak terakhir dipakai.

## 3. Tabel temuan

Urut dari paling berbahaya. Status TERBUKTI berarti saya jalankan ujinya atau membaca kodenya langsung.

| ID | Tingkat | Area | Judul | Dampak bagi toko | Bukti | Cara memperbaiki (saran) | Usaha | Status |
|---|---|---|---|---|---|---|---|---|
| T-01 | Tinggi | A | Server terbuka ke seluruh jaringan lewat HTTP polos | Siapa pun di Wi-Fi toko (pelanggan, tetangga) bisa menyadap PIN dan token sesi, lalu masuk sebagai pemilik | `server.py:3561` `KASIR_HOST` default `0.0.0.0`; banner `server.py:3585` menyarankan buka lewat `http://IP:port` | Default hanya `127.0.0.1`. Akses HP dinyalakan lewat Pengaturan dengan peringatan. Dorong HTTPS untuk akses jaringan. | M | TERBUKTI (kode). Penyadapan sebenarnya tidak diuji |
| T-02 | Tinggi | A/B | Modal (harga beli) bocor ke kasir dan mitra lewat respons penjualan dan pesan error | Kasir bisa melihat margin lewat alat pengembang peramban | Uji: `GET /api/state` sudah menyembunyikan modal (nilai 0), TAPI `POST /api/sales` mengembalikan daftar barang dengan modal asli, dan pesan error stok (409) memuat seluruh daftar barang dengan modal asli | Saring modal di satu tempat (`_send`) untuk semua peran selain pemilik. **Sudah diperbaiki di v2.12.1.** | S | TERBUKTI (uji). Catatan koreksi: laporan awal menyebut `/api/state` bocor; itu keliru, yang bocor adalah dua respons lain |
| B-01 | Sedang | B | Pinjaman kas dibebankan ke semua kasir saat Tutup kasir | Kasir yang tidak menjual apa pun mendapat selisih Rp20.000 saat tutup kasir. Dengan 2 kasir, selisih salah di dua-duanya | Uji: pinjaman Rp20.000 oleh pemilik, lalu `/api/shift` Kasir2 (0 transaksi) menunjukkan `loanOut: 20000`; tutup kasir menghasilkan `diff: 20000`. Kode: `shift_state` (kueri `loans` tanpa filter pengguna) | Catat pinjaman per kasir atau per shift, atau jangan masukkan ke hitungan shift kasir. | S | TERBUKTI (uji) |
| B-02 | Sedang | B | Metode QRIS tidak bisa diverifikasi, dan dikeluarkan dari hitungan laci | Kasir bisa menandai penjualan tunai sebagai "QRIS" dan mengantongi uangnya. Laci tetap cocok, tidak ada selisih | Uji: `POST /api/sales` dengan `method: qris` dan `paid: 0` berhasil (201). Kode: `shift_state` mengurangi QRIS dari `cashTotal` | Tampilkan total QRIS per kasir ke pemilik untuk dicocokkan dengan mutasi. Pertimbangkan kolom 4 digit akhir referensi. | M | TERBUKTI (uji) |
| B-03 | Sedang | B | Tidak ada pencegahan kirim ganda | Klik ganda atau jaringan lambat bisa mencatat transaksi dua kali (stok berkurang 2, uang laci dihitung 2) | Uji: dua `POST /api/sales` identik berturut-turut, dua-duanya 201, stok 375 jadi 373 | Kunci unik per keranjang (UUID dari klien), server menolak kunci yang sama. | S | TERBUKTI (uji) |
| T-03 | Sedang | A/C | Hash PIN ikut dalam berkas cadangan, dan PIN 4 angka bisa ditebak cepat | Flashdisk cadangan yang hilang berarti PIN pemilik bisa ditemukan di luar aplikasi. Dalam uji, PIN 4 angka ketemu dalam 76 detik | `GET /api/backup` memuat `salt` dan `pinHash` tiap pengguna. Uji tebak PIN offline | Jangan sertakan hash di cadangan luar, atau enkripsi dengan kata sandi. Naikkan iterasi PBKDF2 dan minimal PIN 6 angka. | M | TERBUKTI (uji) |
| T-04 | Sedang | A/C | Tidak ada batas waktu koneksi HTTP | Satu HP di Wi-Fi bisa menahan ratusan koneksi sehingga kasir macet | Uji: 100 koneksi setengah terbuka tetap terbuka setelah 20 detik. `Handler` tidak punya `timeout`; hanya server HTTPS yang punya 15 detik | Set `Handler.timeout = 15`, batasi jumlah koneksi bersamaan. | S | TERBUKTI (uji) |
| T-05 | Sedang | A | Pustaka efek (GSAP/Motion/Lenis) dari CDN tanpa SRI | Jika CDN atau paketnya disusupi, kode asing berjalan di aplikasi kasir dengan sesi pemilik. Ini dari rilis v2.12.0 | `index.html`, fungsi `fxLoad` memuat dari `cdn.jsdelivr.net` sebagai cadangan | Pakai hanya `vendor/` (hasil `ambil-pustaka.py`) atau tambahkan `integrity` (SRI). Hapus cadangan CDN. | S | TERBUKTI (kode) |
| D-01 | Sedang | D | OCR bisa mengambil nomor pengirim sebagai tujuan tanpa peringatan | Catatan pulsa/e-wallet tercatat dengan nomor salah | Uji: bukti DANA tanpa baris "DANA Account" dan dengan "DANA ID 082212346266" menghasilkan `target=082212346266`, `notes=[]` | Beri peringatan jika nomor tujuan tidak berlabel. Jangan isi otomatis dari nomor tanpa label "ID". | S | TERBUKTI (uji) |
| C-01 | Sedang | C | `/api/reset` menghapus barang dan penjualan tanpa PIN ulang dan setengah-setengah | Sesi pemilik yang tertinggal terbuka bisa menghapus riwayat. Shift, kas, pinjaman, kerusakan, dan pembelian tidak dibersihkan sehingga data yatim | `server.py:2078` `reset_all`: hanya sale_items, sales, foto, unit, produk | Minta PIN pemilik, buat cadangan sebelum reset, atau bersihkan semua tabel terkait. Tampilan konfirmasi di klien belum saya periksa. | S | TERBUKTI (kode) |
| G-01 | Sedang | G | Kode sulit dirawat dan tanpa tes | Setiap perbaikan berisiko merusak fitur lain. Paket tidak menyertakan tes | `_api` panjangnya 1.010 baris; 60 `except Exception` (5 menelan error diam-diam); tidak ada folder tes | Pecah `_api` per modul. Sertakan suite tes yang saya pakai selama pengembangan. | L | TERBUKTI |
| B-04 | Rendah | A/B | Peran mitra bisa menjual di kasir toko dan melihat laci | Mitra pulsa seharusnya hanya mengurus buku pulsa | Uji: mitra `POST /api/sales` 201; `GET /api/drawer` 200 | Batasi mitra ke Buku pulsa & token. | S | TERBUKTI (uji) |
| B-05 | Rendah | B | Angka sangat besar menyebabkan error 500, desimal dipotong diam-diam | Pesan error tidak jelas. `qty 1.5` jadi 1, `paid 100000.7` jadi 100001 | Uji: `paid = 10**30` dan `2**63` menghasilkan 500 | Validasi tipe integer dan batas atas di `to_int`. | S | TERBUKTI (uji) |
| B-06 | Rendah | B | Shift hanya dihitung sejak pukul 00.00 hari ini | Kasir lupa Tutup kasir kemarin: penjualan kemarin tidak masuk shift mana pun | Kode `shift_state`: `start = max(midnight, last)` | Mulai dari tutup kasir terakhir, bukan tengah malam. | S | TERBUKTI (kode) |
| B-07 | Rendah | B | Buku pulsa menerima tanggal 1970 atau 2100 dan nomor tujuan 5.000 karakter | Kasir bisa mundurkan tanggal catatan. Data membengkak | Uji: `time=0`, `time=4102444800000`, target `9`×5000, semuanya 201 | Batasi rentang tanggal (misal ±1 hari untuk kasir) dan panjang nomor. | S | TERBUKTI (uji) |
| T-06 | Rendah | A | Daftar pengguna dan peran terbuka tanpa login | Orang di jaringan tahu nama akun pemilik | `GET /api/auth/status` publik (dibutuhkan layar pilih pengguna) | Tampilkan hanya setelah ada kode pasangan, atau sembunyikan peran. | S | TERBUKTI (uji) |
| C-02 | Rendah | C | Pulihkan cadangan memberi nomor id baru pada catatan pulsa dan kas usaha | Isi data tetap sama; hanya nomor id bergeser | Uji bandingkan sebelum dan sesudah restore | Pertahankan id asli saat restore. | S | TERBUKTI (uji) |
| C-03 | Rendah | C | Server menolak 1 dari 30 permintaan serentak (koneksi direset) | Pada jam ramai satu permintaan bisa gagal, kasir perlu ulangi | Uji 30 penjualan paralel: 5 sukses, 24 ditolak stok habis, 1 koneksi direset | Naikkan `request_queue_size`. | S | TERBUKTI (uji, 1x) |
| E-01 | Rendah | E | Tombol di Buku pulsa terlalu kecil di HP | Salah ketuk | Lebar 360 px: 18 tombol tinggi 28–34 px | Minimal 40–44 px. | S | TERBUKTI (uji) |

## Status perbaikan Tahap 1 (v2.12.1)

Diperbaiki dan diuji (v2.12.1): T-02, B-01, B-03, B-04, B-05, B-07. Diperbaiki dan diuji (v2.12.2, Tahap 2): T-01 (akses HP jadi pengaturan, https wajib untuk HP), T-04 dan C-03 (timeout 30 detik, batas koneksi per perangkat, antrean lebih besar), T-05 (CDN dihapus). Catatan B-01: pinjaman kas kini hanya masuk hitungan Tutup kasir akun yang mencatatnya (pemilik), bukan semua kasir.

Diperbaiki dan diuji (v2.12.3, Tahap 3): T-03 sebagian (PIN pemilik/mitra minimal 6 angka, pengaman PIN 5x lebih kuat, PIN lemah ditandai dan diingatkan; hash PIN tetap ada di berkas cadangan agar pulihkan di komputer baru tetap bisa login), C-01 (reset wajib PIN, ada salinan pengaman, data terkait dibersihkan), B-02 sebagian (tabel QRIS per kasir di laporan; verifikasi referensi pembayaran belum dibuat).

## 4. Yang sudah baik (jangan diubah sembarangan)

- **Hak akses.** Setiap endpoint diuji dengan 4 identitas (tanpa token, kasir, mitra, pemilik). Semua endpoint khusus pemilik menolak kasir dan mitra (403) dan tanpa token (401). Hanya T-02 dan B-04 yang terlalu longgar.
- **PIN.** PBKDF2 dengan salt acak per pengguna, batas 5 kesalahan per 5 menit per IP dan akun, sesi terhapus saat PIN diganti, pengguna nonaktif langsung ditolak.
- **Injeksi.** Payload SQL di semua parameter pencarian dan tanggal menghasilkan hasil kosong atau 400, tabel utuh. Kueri memakai parameter. Tidak ada XSS: nama barang, kategori, pelanggan, catatan, nama toko, dan nama akun berisi tag HTML tampil sebagai teks di semua halaman yang dibuka.
- **Perhitungan uang.** 400 transaksi acak: total, baris, kembalian, stok, dan laci cocok dengan hitungan independen. Promo gratis aman saat stok hadiah kurang. Void mengembalikan stok dan laci, void kedua ditolak. Omzet laporan keuangan sama dengan jumlah penjualan.
- **Stok dan konkurensi.** 30 kasir serentak berebut 5 barang menghasilkan tepat 5 penjualan, stok akhir 0.
- **Cadangan dan pulihkan.** Penjualan, item, pelanggan, produk, shift, laci, log laci, pinjaman, pengaturan, dan pengguna kembali utuh (jumlah baris dan isi). Pulihkan juga mengosongkan sesi sehingga semua perlu login ulang.
- **Zona waktu.** Pergantian bulan Buku pulsa benar di WIB (uji 1 Desember 03.00 WIB masuk Desember).
- **Skala.** Dengan tambahan 50.000 penjualan: daftar penjualan, laporan keuangan, dan penjualan baru masih di bawah 0,05 detik.
- **Fungsi tanpa pustaka.** Aplikasi tetap berjalan normal saat pustaka efek tidak ada.

## 5. Yang tidak teruji

- **Pemasangan Windows, auto-start, dan Python 3.12–3.14.** Skrip PowerShell dan batch butuh Windows. Hanya dibaca sekilas.
- **Pembungkus Android.** Tidak dibangun dan tidak dijalankan.
- **OCR sungguhan.** Pustaka RapidOCR tidak terpasang di lingkungan ini. Hanya parser teks yang diuji dengan baris tiruan.
- **Penyadapan jaringan** (T-01), HTTPS dengan sertifikat sendiri, firewall Windows.
- **Mati listrik atau proses dimatikan paksa** saat menyimpan transaksi. Mode WAL dan `BEGIN IMMEDIATE` ada di kode, tapi tidak diuji dengan memutus proses.
- **`perbarui.py` dan rollback.** Dibaca; satu bug daftar berkas (ambil-pustaka.py) sudah diperbaiki di v2.12.0 revisi terakhir. Uji penuh dengan ZIP asli belum dilakukan.
- **Unggahan nota (xlsx/foto), cetak nota, kunci lisensi.** Hanya diperiksa hak aksesnya.
- **Konfirmasi UI** untuk tombol reset (C-01).

## 6. Rencana perbaikan bertahap

**Tahap 1: tutup celah uang dan data (1–2 hari kerja)**
1. T-02: hapus `cost` dari respons non-owner. Tes: token kasir tidak menemukan kunci `cost` di `/api/state` dan `/api/sales`.
2. B-01: pinjaman tidak ikut shift kasir. Tes: kasir tanpa penjualan menutup kasir dengan selisih 0 saat ada pinjaman.
3. B-03: kunci unik per keranjang. Tes: dua POST dengan kunci sama hanya membuat satu transaksi.
4. B-04, B-05, B-07: batasan peran mitra, validasi angka dan tanggal. Tes: nilai batas dan desimal.

**Tahap 2: keamanan jaringan**
5. T-01: bind `127.0.0.1` secara default, HP lewat pengaturan, dorong HTTPS. Tes: server tidak menjawab dari alamat LAN pada pengaturan default.
6. T-04 dan C-03: timeout koneksi dan antrean. Tes: 100 koneksi menggantung tertutup sendiri dalam 15 detik.
7. T-05: hapus fallback CDN atau pakai SRI.

**Tahap 3: ketahanan data**
8. T-03: PIN minimal 6 angka dan hash tidak masuk cadangan luar.
9. C-01: PIN ulang dan cadangan sebelum reset, bersihkan tabel terkait.
10. B-02: laporan QRIS per kasir untuk dicocokkan pemilik.

**Tahap 4: kualitas**
11. D-01: peringatan OCR untuk nomor tanpa label. G-01: pecah `_api` dan sertakan tes otomatis dalam paket.

Untuk setiap perbaikan, jalankan ulang suite tes lama (registrasi, nota, margin, buku, usaha pulsa, PIN, efek) agar tidak ada fitur yang rusak.

## 7. Temuan di luar area sesi

Tidak ada.

## Status perbaikan Tahap 4 (v2.12.4)

- D-01: SELESAI. OCR tidak lagi memakai nomor berlabel "ID" sebagai tujuan; nomor tanpa label diberi peringatan. Diuji dengan 5 skenario parser.
- E-01: SELESAI. Di lebar 360 px, tombol Buku yang lebih kecil dari 36 px: 0 (sebelumnya 18).
- Regresi: t_buku_ui 16, t_buku_api 21, t_buku_ocr 14, t_biz_ui 11, t_pin 7, t_tahap1 38, t_tahap3 27, semuanya lulus.
- Belum dikerjakan: G-01, T-06, B-06, C-02, B-02 penuh.

## Status perbaikan Tahap 5 (v2.12.5)

- B-06: SELESAI. Shift dimulai dari tutup kasir terakhir. Diuji: penjualan 30 jam lalu setelah tutup kasir ikut terhitung.
- B-02 (penuh): SELESAI. Kolom 4 digit akhir referensi QRIS disimpan, tampil di Riwayat, ikut cadangan, dan laporan QRIS per kasir menampilkan jumlah transaksi tanpa referensi. Catatan: referensi bersifat disarankan, bukan wajib, dan tetap tidak bisa membuktikan uang benar-benar masuk; pencocokan dengan mutasi rekening tetap diperlukan.
- C-02: SELESAI. Id svc_log dan biz_cash dipertahankan saat restore; cadangan lama tanpa id tetap dapat dipulihkan.
- T-06: SELESAI sebagian. Dari perangkat selain komputer kasir, /api/auth/status hanya memberi nama (peran disamarkan, urutan alfabet). Nama pengguna masih terlihat karena layar pilih pengguna membutuhkannya; risiko lebih kecil karena pemasangan baru hanya membuka kasir di komputer kasir.
- Regresi: qris_ui 11, qris_api 13, pin 7, biz_ui 11, biz_api 24, buku_ui 16, buku_api 21, laci_api 15, nota_api 18, tahap1 38, tahap3 27, uji baru v2.12.5 14; semuanya lulus.
- Belum dikerjakan: G-01 (memecah `_api`, menyertakan tes).

## Status perbaikan Tahap 6 (v2.12.6)

- G-01: SELESAI. `_api` dipecah menjadi 7 metode per topik; daftar 87 pola rute sebelum dan sesudah identik, tidak ada nama tak terdefinisi (diperiksa dengan symtable). Folder `tests` dengan 8 rangkaian tes API dan runner `jalankan-tes.py` disertakan; seluruhnya lulus pada kode hasil pemecahan. Tes tampilan (pin, buku, usaha, qris) juga lulus. Tes tampilan tidak disertakan karena butuh Playwright.
- Semua temuan audit kini tertangani, kecuali T-06 yang hanya sebagian (nama pengguna masih terlihat di layar pilih pengguna) dan catatan B-02 (referensi QRIS disarankan, bukan bukti).


## Audit lanjutan: fitur v2.12.4 sampai v2.12.14 (dikerjakan di v2.12.15)

Cakupan: log aktivitas, cadangan harian otomatis, pemulihan dari daftar salinan, pemisahan Layanan ke Buku, shift dari tutup kasir terakhir, referensi QRIS, daftar pengguna jarak jauh, ekspor CSV. Metode: membaca kode baru, mencocokkan seluruh rute yang mengubah data dengan daftar rute yang dicatat log, lalu menguji tiap dugaan pada salinan sementara.

**Temuan dan status**

| No | Tingkat | Temuan | Bukti | Status |
|---|---|---|---|---|
| H-01 | Tinggi | `/api/topup` tidak punya antarmuka lagi tetapi masih aktif. Kasir bisa memanggilnya langsung (tarik tunai Rp900.000 diterima, 201), mengurangi hitungan uang laci sehingga selisih tertutup, dan kejadian ini tidak masuk Log aktivitas. | Uji langsung sebagai kasir | SELESAI: endpoint dan fungsinya dihapus; riwayat lama tetap terhitung |
| H-02 | Sedang | Salinan harian dibuat sekali di awal hari (saat aplikasi pertama berjalan), jadi saat error fatal sore hari, salinan hari itu bisa tertinggal sehari penuh. Hanya "terbaru" (30 menit) yang segar. | Pembacaan kode | SELESAI: diperbarui tiap 2 jam bila data berubah; diuji dengan jam berkas dimundurkan |
| H-03 | Rendah-sedang | Ekspor CSV tidak menetralkan teks berawalan `=`, `+`, `-`, `@` (nama pelanggan, catatan, nama barang hasil impor): bisa dijalankan Excel sebagai rumus oleh pemilik. | Uji fungsi pengaman di Node | SELESAI di 6 ekspor |
| H-04 | Rendah | Percobaan ditolak (403) pada alamat bernomor id berbeda tercatat sebagai baris berbeda, sehingga pengguna dalam bisa menggemukkan log. | 60 baris dari 60 permintaan | SELESAI: id digabung, dedup berlaku |
| H-05 | Rendah | Log pengaturan hanya menyebut nama pengaturan, bukan nilainya (mis. akses HP dinyalakan atau dimatikan). | Uji langsung | SELESAI untuk pengaturan on/off |
| H-06 | Rendah | Cadangan manual tidak tercatat atas nama pemilik; pembersihan cadangan bisa gagal oleh berkas bertanggal tidak sah (toko-99999999.db). | Pembacaan kode, uji | SELESAI |
| H-07 | Info | Dokumen menyebut folder `data/backups` dan "14 hari"; yang benar `data/cadangan` dan 30 hari + 12 bulan. | Pembacaan | SELESAI |

**Diperiksa dan aman**
- Hanya pemilik yang dapat membuka Log aktivitas, daftar dan unduhan cadangan, serta memulihkan; kasir mendapat 403 (diuji).
- Nama berkas cadangan divalidasi ketat; lima percobaan path traversal (`../`, `%2e%2e`, byte nol, `sebelum-...` dengan `../`) semuanya ditolak 400.
- Pemulihan meminta PIN pemilik dan membuat salinan pengaman lebih dulu.
- Rantai hash tetap utuh dalam uji konkurensi (3 pengubah serentak dan 3 pencoba ditolak serentak, 139 catatan). Penulisan log dikunci di dalam proses sehingga rantai tidak bercabang.
- Banjir percobaan login gagal (200 percobaan) hanya menghasilkan satu baris berkat dedup.
- PIN dan kode pemulihan tidak pernah masuk log. Tampilan log melepas HTML dari teks (tidak ada XSS) dan pencarian memakai parameter, bukan penggabungan SQL.
- Referensi QRIS dibersihkan ke huruf/angka maksimal 8 karakter di server.

**Risiko yang tetap (diterima, perlu diketahui pemilik)**
- Rantai hash hanya mendeteksi pengubahan biasa; orang yang menguasai file database dan paham caranya dapat menyusun ulang rantai. Untuk bukti yang lebih kuat, simpan salinan log di luar komputer (cadangan flashdisk).
- Salinan harian berada di komputer yang sama dengan data. Kerusakan disk menghilangkan keduanya; gunakan cadangan flashdisk/folder cloud.
- Memulihkan salinan lama juga mengembalikan PIN seperti saat salinan dibuat.
- Layar pilih pengguna di HP masih menampilkan nama pengguna (T-06, sebagian).
- Aplikasi Android hanya membuat cadangan selagi prosesnya hidup; sistem Android dapat mematikan aplikasi di latar belakang.
- `/api/auth/setup` bisa dipanggil siapa saja sebelum pemilik pertama dibuat; selesaikan pengaturan awal sebelum membuka akses HP.

## Audit lanjutan 2: fitur v2.12.15 sampai v2.12.25 (diperbaiki di v2.12.26)

Cakupan: halaman Admin baru dan urutan menu, perbaikan scroll (Lenis), grafik tren penjualan (`/api/reports/trend`), tema warna (termasuk `defaultTheme` dan impor palet), pengurutan tabel Buku pulsa & token.

### Temuan yang diperbaiki
| ID | Tingkat | Temuan | Perbaikan |
|---|---|---|---|
| I-01 | Rendah | Sesudah tabel Buku bisa diurutkan, label tiap sel di tampilan HP ikut membawa simbol panah ("Nominal↕") karena label diambil dari teks judul kolom | Simbol panah dibuang saat membuat label |
| I-02 | Rendah | Judul kolom yang bisa diurutkan tidak bisa dipakai dengan keyboard (Enter/Spasi) | Ditambahkan penanganan keyboard |
| I-03 | Rendah | Kolom tempel impor palet tidak dibatasi panjangnya | Dibatasi 4.000 karakter |
| I-04 | Info | Belum ada tes yang membuktikan angka grafik tren sama dengan penjualan asli | Tes baru: omzet dan jumlah transaksi tren = penjualan tidak batal, urutan tanggal benar |

### Diperiksa dan aman
- `/api/reports/trend`: khusus pemilik (kasir 403, tanpa login ditolak), parameter `tz` dibatasi dan nilai tidak valid tidak membuat error, semua kueri berparameter, transaksi batal tidak dihitung, memakai indeks `idx_items_sale`.
- `defaultTheme`: hanya nama tema bawaan atau `dark|light` + 4 kode hex (regex penuh); input lain ditolak 400; hanya pemilik yang boleh mengubah; tercatat di Log aktivitas. Nilai itu juga tampil di `/api/auth/status` tanpa login, tetapi hanya berisi nama tema atau kode warna.
- Tema kustom: warna diterapkan hanya dari kode hex yang sudah divalidasi, tidak ada HTML dari input pengguna; kontras teks/aksen diperiksa dan bisa diperbaiki otomatis.
- Tooltip grafik tren dan nama di tabel Buku memakai escape HTML.
- Pengurutan tabel hanya mengubah tampilan, tidak menyentuh data.
- Daftar menu (`menuOrder`) hanya menerima kunci yang dikenal, tanpa duplikat, maksimal 40.

### Risiko yang diterima
- Tema bawaan toko terlihat sebelum login (hanya berisi pilihan warna).
- Grafik tren memakai selisih zona waktu perangkat saat ini; tidak ada koreksi jam musim panas (tidak berlaku di Indonesia).
- Belum diuji di perangkat Android sungguhan dan dengan Lenis asli di komputer pemilik.
