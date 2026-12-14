"""Log aktivitas Kasir Toko.

Setiap tindakan penting (masuk, penjualan, ubah barang, pengaturan, cadangan, dst) dicatat sebagai
satu kalimat. Catatan hanya bisa ditambah; aplikasi tidak menyediakan cara mengubah atau menghapusnya.
Tiap baris memuat hash dari baris sebelumnya (rantai), sehingga baris yang diubah atau dihapus
lewat cara lain bisa terdeteksi oleh periksa_keutuhan().

Bagian kalimat yang ditebalkan ditandai [[seperti ini]].
"""
import hashlib
import re
import threading
import time

_kunci = threading.Lock()

SKEMA = """
CREATE TABLE IF NOT EXISTS audit_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    user_id INTEGER,
    user_name TEXT,
    role TEXT,
    cat TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    text TEXT NOT NULL,
    ip TEXT,
    prev TEXT,
    hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
CREATE INDEX IF NOT EXISTS idx_audit_cat ON audit_log(cat);
"""

KATEGORI = {
    "masuk": "Masuk & keluar",
    "gagal": "Percobaan gagal",
    "penjualan": "Penjualan",
    "barang": "Barang & harga",
    "keuangan": "Kas & keuangan",
    "buku": "Buku pulsa & token",
    "akun": "Akun & PIN",
    "pengaturan": "Pengaturan",
    "cadangan": "Cadangan & pemulihan",
    "sistem": "Sistem",
}


def siapkan(conn):
    conn.executescript(SKEMA)


def rp(n):
    try:
        return "Rp" + format(int(n), ",").replace(",", ".")
    except Exception:
        return "Rp0"


def B(x):
    """Tandai bagian kalimat yang ditebalkan."""
    return "[[%s]]" % str(x).replace("[[", "(").replace("]]", ")")


def _hash(prev, ts, user_id, user_name, cat, text, ip):
    s = "|".join([prev or "", str(ts), str(user_id or ""), user_name or "", cat, text, ip or ""])
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def catat(conn, aktor, teks, kat="sistem", level="info", ip="", ts=None, dedup=0):
    """Tambahkan satu catatan. Tidak pernah melempar galat (mencatat tidak boleh menggagalkan transaksi)."""
    try:
        ts = int(ts if ts is not None else time.time() * 1000)
        aktor = aktor or {}
        uid, nama, role = aktor.get("id"), aktor.get("name"), aktor.get("role")
        teks = str(teks)[:600]
        with _kunci:
            if dedup:   # peristiwa berulang yang sama (mis. serangan menebak PIN) tidak dicatat berkali-kali dalam waktu singkat
                dup = conn.execute("SELECT 1 FROM audit_log WHERE text=? AND COALESCE(user_name,'')=? AND ts>=? LIMIT 1",
                                   (teks, nama or "", ts - dedup * 1000)).fetchone()
                if dup:
                    return False
            last = conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            prev = last[0] if last else ""
            h = _hash(prev, ts, uid, nama, kat, teks, ip)
            conn.execute(
                "INSERT INTO audit_log(ts,user_id,user_name,role,cat,level,text,ip,prev,hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ts, uid, nama, role, kat, level, teks, ip or "", prev, h))
        return True
    except Exception:
        return False


def periksa_keutuhan(conn):
    """Telusuri seluruh rantai. Mengembalikan {ok, count, brokenAt}."""
    prev = ""
    n = 0
    for r in conn.execute("SELECT id,ts,user_id,user_name,cat,text,ip,prev,hash FROM audit_log ORDER BY id"):
        n += 1
        if (r["prev"] or "") != prev or _hash(prev, r["ts"], r["user_id"], r["user_name"], r["cat"], r["text"], r["ip"]) != r["hash"]:
            return {"ok": False, "count": n, "brokenAt": r["id"]}
        prev = r["hash"]
    return {"ok": True, "count": n, "brokenAt": None}


def cari(conn, q):
    """Ambil catatan terbaru lebih dulu. q: before (id), limit, text, user, cat, since, until (ms)."""
    sql, args = [], []
    if q.get("before"):
        sql.append("id < ?"); args.append(int(q["before"]))
    if q.get("cat") and q["cat"] != "semua":
        sql.append("cat = ?"); args.append(q["cat"])
    if q.get("user"):
        sql.append("user_name = ?"); args.append(q["user"])
    if q.get("text"):
        sql.append("text LIKE ? ESCAPE '\\'")
        args.append("%" + re.sub(r"([\\%_])", r"\\\1", q["text"]) + "%")
    if q.get("since"):
        sql.append("ts >= ?"); args.append(int(q["since"]))
    if q.get("until"):
        sql.append("ts < ?"); args.append(int(q["until"]))
    lim = max(1, min(int(q.get("limit") or 100), 500))
    rows = conn.execute("SELECT id,ts,user_id,user_name,role,cat,level,text,ip FROM audit_log" +
                        (" WHERE " + " AND ".join(sql) if sql else "") + " ORDER BY id DESC LIMIT ?", args + [lim + 1]).fetchall()
    more = len(rows) > lim
    rows = rows[:lim]
    return {"items": [{"id": r["id"], "ts": r["ts"], "user": r["user_name"] or "", "role": r["role"] or "", "cat": r["cat"],
                       "level": r["level"], "text": r["text"], "ip": r["ip"] or ""} for r in rows], "more": more}


def daftar_pengguna(conn):
    return [r[0] for r in conn.execute("SELECT DISTINCT user_name FROM audit_log WHERE user_name IS NOT NULL AND user_name<>'' ORDER BY user_name")]


def semua_baris(conn):
    return [tuple(r) for r in conn.execute("SELECT id,ts,user_id,user_name,role,cat,level,text,ip FROM audit_log ORDER BY id")]


def gabung_setelah_pulih(conn, baris_lama):
    """Setelah database diganti salinan lama, tambahkan lagi catatan yang lebih baru dari salinan itu
    (rantai dihitung ulang di atas ujung rantai salinan) supaya riwayat tidak hilang karena pemulihan."""
    try:
        siapkan(conn)
        mx = conn.execute("SELECT COALESCE(MAX(id),0) FROM audit_log").fetchone()[0]
        n = 0
        for (i, ts, uid, nama, role, kat, level, teks, ip) in baris_lama:
            if i > mx:
                catat(conn, {"id": uid, "name": nama, "role": role}, teks, kat, level, ip, ts)
                n += 1
        return n
    except Exception:
        return 0


# ---------------------------------------------------------------- kalimat per rute
PERAN = {"owner": "pemilik", "kasir": "kasir", "mitra": "mitra pulsa & token"}
KAS = {"in": "kas masuk", "out": "kas keluar", "masuk": "kas masuk", "keluar": "kas keluar"}


def _g(d, k, default=""):
    try:
        v = d.get(k, default)
        return default if v is None else v
    except Exception:
        return default


def _nama(x, cadang="data"):
    return B(x) if x else B(cadang)


class Ctx:
    def __init__(self, aktor, b, r, m, before, conn):
        self.aktor, self.b, self.r, self.m, self.before, self.conn = aktor, b or {}, r if isinstance(r, dict) else {}, m, before or {}, conn

    @property
    def A(self):
        return B((self.aktor or {}).get("name") or "Seseorang")


def _produk_ubah(c):
    sb, sa = c.before, c.r or {}
    nm = sa.get("name") or sb.get("name") or ("#" + c.m.group(1))
    ch = []
    for k, lab, fmt in (("name", "nama", str), ("price", "harga jual", rp), ("cost", "modal", rp), ("stock", "stok", str), ("unit", "satuan", str), ("cat", "kategori", str), ("barcode", "barcode", str)):
        if k in sa and k in sb and sa[k] != sb[k]:
            ch.append("%s %s → %s" % (lab, fmt(sb[k]) or "-", fmt(sa[k]) or "-"))
    return ("barang", "%s mengubah barang %s: %s" % (c.A, B(nm), "; ".join(ch) if ch else "tanpa perubahan nilai"))


def _hapus_produk(c):
    return ("barang", "%s menghapus barang %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))), "warn")


def _pengguna_ubah(c):
    nm = c.before.get("name") or ("#" + c.m.group(1))
    if c.m.string and c.b:
        ch = []
        if "name" in c.b and c.b["name"] != c.before.get("name"):
            ch.append("nama → %s" % c.b["name"])
        if "role" in c.b and c.b["role"] != c.before.get("role"):
            ch.append("peran %s → %s" % (PERAN.get(c.before.get("role"), c.before.get("role")), PERAN.get(c.b["role"], c.b["role"])))
        if c.b.get("pin"):
            ch.append("PIN diganti")
        if "active" in c.b and bool(c.b["active"]) != bool(c.before.get("active", 1)):
            ch.append("akun " + ("diaktifkan" if c.b["active"] else "dinonaktifkan"))
        return ("akun", "%s mengubah akun %s: %s" % (c.A, B(nm), "; ".join(ch) if ch else "tanpa perubahan"), "warn" if c.b.get("pin") else "info")
    return ("akun", "%s mengubah akun %s" % (c.A, B(nm)))


def _jual(c):
    s = _g(c.r, "sale", {}) or {}
    meta = "QRIS" if _g(c.b, "method") == "qris" else "tunai"
    return ("penjualan", "%s mencatat penjualan No. %s senilai %s (%s)" % (c.A, B(s.get("no", "?")), B(rp(s.get("total", 0))), meta))


def _batal(c):
    sale = c.before
    alasan = _g(c.b, "reason")
    return ("penjualan", "%s membatalkan penjualan No. %s senilai %s%s" % (c.A, B(c.m.group(1)), B(rp(sale.get("total", 0))), (" (alasan: %s)" % alasan) if alasan else ""), "warn")


def _tutup_kasir(c):
    r = c.r
    diff = int(r.get("diff") or 0)
    sel = "pas" if diff == 0 else ("lebih %s" % rp(diff) if diff > 0 else "kurang %s" % rp(-diff))
    return ("keuangan", "%s menutup kasir: %s transaksi, uang di laci %s, selisih %s" % (c.A, B(r.get("count", 0)), B(rp(r.get("counted", 0))), B(sel)), "warn" if diff else "info")


def _pengaturan(c):
    def _nilai(k):
        v = c.b.get(k)
        return (": " + ("aktif" if v else "nonaktif")) if isinstance(v, bool) else ""
    kunci = [k for k in c.b.keys() if k not in ("pin",)]
    peta = {"storeName": "nama toko", "lowStock": "batas stok menipis", "kasirPriceEdit": "kasir boleh ubah harga", "lanAccess": "akses HP lewat Wi-Fi",
            "lanHttpsOnly": "wajib alamat aman", "fees": "biaya admin", "menuOrder": "urutan menu", "defaultTheme": "tema bawaan toko", "receiptHeader": "kepala struk", "receiptFooter": "kaki struk"}
    return ("pengaturan", "%s mengubah pengaturan: %s" % (c.A, B(", ".join(peta.get(k, k) + _nilai(k) for k in kunci[:8]) or "-")))


ROUTES = [
    ("POST", r"/api/auth/setup", lambda c: ("akun", "%s menyiapkan toko dan membuat akun pemilik pertama" % B(_g(c.r.get("user", {}) if isinstance(c.r.get("user"), dict) else {}, "name", "Pemilik")))),
    ("POST", r"/api/auth/login", lambda c: ("masuk", "%s masuk sebagai %s" % (B(_g(c.r.get("user") or {}, "name", "?")), PERAN.get(_g(c.r.get("user") or {}, "role"), "pengguna")))),
    ("POST", r"/api/auth/logout", lambda c: ("masuk", "%s keluar" % c.A)),
    ("POST", r"/api/auth/change-pin", lambda c: ("akun", "%s mengganti PIN-nya sendiri" % c.A, "warn")),
    ("POST", r"/api/auth/recovery-code", lambda c: ("akun", "%s membuat kode pemulihan PIN yang baru" % c.A, "warn")),
    ("POST", r"/api/auth/reset-pin", lambda c: ("akun", "PIN pemilik diatur ulang memakai kode pemulihan", "warn")),
    ("POST", r"/api/auth/approve", lambda c: ("akun", "%s meminta persetujuan pemilik, disetujui dengan PIN %s" % (c.A, B(_g(c.r, "by", "pemilik"))))),
    ("POST", r"/api/shift/close", _tutup_kasir),
    ("POST", r"/api/sales", _jual),
    ("POST", r"/api/sales/(\d+)/void", _batal),
    ("POST", r"/api/products", lambda c: ("barang", "%s menambah barang %s (harga jual %s)" % (c.A, B(_g(c.r, "name", _g(c.b, "name", "?"))), B(rp(_g(c.r, "price", _g(c.b, "price", 0))))))),
    ("PUT", r"/api/products/(\d+)", _produk_ubah),
    ("DELETE", r"/api/products/(\d+)", _hapus_produk),
    ("PUT", r"/api/products/(\d+)/photo", lambda c: ("barang", "%s mengganti foto barang %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))))),
    ("DELETE", r"/api/products/(\d+)/photo", lambda c: ("barang", "%s menghapus foto barang %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))))),
    ("POST", r"/api/products/import", lambda c: ("barang", "%s mengimpor daftar barang" % c.A, "warn")),
    ("POST", r"/api/purchase", lambda c: ("keuangan", "%s mencatat barang masuk (pembelian stok)" % c.A)),
    ("POST", r"/api/purchases/delete", lambda c: ("keuangan", "%s menghapus catatan pembelian" % c.A, "warn")),
    ("POST", r"/api/cash", lambda c: ("keuangan", "%s mencatat %s %s%s" % (c.A, B(KAS.get(_g(c.b, "kind"), "kas")), B(rp(_g(c.b, "amount", 0))), (": " + str(_g(c.b, "note"))) if _g(c.b, "note") else ""))),
    ("POST", r"/api/cash/(\d+)/void", lambda c: ("keuangan", "%s membatalkan catatan kas No. %s" % (c.A, B(c.m.group(1))), "warn")),
    ("POST", r"/api/assets", lambda c: ("keuangan", "%s mencatat aset %s seharga %s" % (c.A, B(_g(c.b, "name", "?")), B(rp(_g(c.b, "cost", 0)))))),
    ("POST", r"/api/assets/(\d+)/void", lambda c: ("keuangan", "%s membatalkan catatan aset No. %s" % (c.A, B(c.m.group(1))), "warn")),
    ("POST", r"/api/finance/close", lambda c: ("keuangan", "%s menutup buku bulan %s" % (c.A, B(_g(c.b, "ym", "?"))))),
    ("POST", r"/api/finance/reopen", lambda c: ("keuangan", "%s membuka kembali buku bulan %s" % (c.A, B(_g(c.b, "ym", "?"))), "warn")),
    ("POST", r"/api/loans", lambda c: ("keuangan", "%s mencatat pinjaman kas untuk %s sebesar %s" % (c.A, B(_g(c.b, "person", "?")), B(rp(_g(c.b, "amount", 0)))))),
    ("POST", r"/api/loans/(\d+)/void", lambda c: ("keuangan", "%s membatalkan catatan pinjaman kas No. %s" % (c.A, B(c.m.group(1))), "warn")),
    ("POST", r"/api/damages", lambda c: ("keuangan", "%s mencatat barang rusak/hilang sebanyak %s" % (c.A, B(_g(c.b, "qty", "?"))))),
    ("POST", r"/api/damages/(\d+)/void", lambda c: ("keuangan", "%s membatalkan catatan barang rusak No. %s" % (c.A, B(c.m.group(1))), "warn")),
    ("POST", r"/api/drawer/count", lambda c: ("keuangan", "%s menghitung ulang isi laci uang" % c.A)),
    ("POST", r"/api/svclog", lambda c: ("buku", "%s mencatat %s %s untuk %s di Buku pulsa & token" % (c.A, B(_g(c.b, "kind", "layanan")), B(rp(_g(c.b, "amount", 0))), B(_g(c.b, "target", "?"))))),
    ("PUT", r"/api/svclog/(\d+)", lambda c: ("buku", "%s mengubah catatan Buku No. %s (%s)" % (c.A, B(c.m.group(1)), B(c.before.get("target") or "?")))),
    ("DELETE", r"/api/svclog/(\d+)", lambda c: ("buku", "%s menghapus catatan Buku %s %s untuk %s" % (c.A, B(c.before.get("kind") or "?"), B(rp(c.before.get("amount") or 0)), B(c.before.get("target") or "?")), "warn")),
    ("POST", r"/api/biz/cash", lambda c: ("buku", "%s mencatat kas usaha %s %s" % (c.A, B(_g(c.b, "kind", "?")), B(rp(_g(c.b, "amount", 0)))))),
    ("DELETE", r"/api/biz/cash/(\d+)", lambda c: ("buku", "%s menghapus catatan kas usaha %s %s" % (c.A, B(c.before.get("kind") or "?"), B(rp(c.before.get("amount") or 0))), "warn")),
    ("POST", r"/api/customers", lambda c: ("buku", "%s menambah pelanggan %s" % (c.A, B(_g(c.b, "name", "?"))))),
    ("PUT", r"/api/customers/(\d+)", lambda c: ("buku", "%s mengubah data pelanggan %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))))),
    ("DELETE", r"/api/customers/(\d+)", lambda c: ("buku", "%s menghapus pelanggan %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))), "warn")),
    ("POST", r"/api/users", lambda c: ("akun", "%s membuat akun %s sebagai %s" % (c.A, B(_g(c.b, "name", "?")), PERAN.get(_g(c.b, "role"), _g(c.b, "role", "kasir"))), "warn")),
    ("PUT", r"/api/users/(\d+)", _pengguna_ubah),
    ("DELETE", r"/api/users/(\d+)", lambda c: ("akun", "%s menghapus akun %s" % (c.A, B(c.before.get("name") or ("#" + c.m.group(1)))), "warn")),
    ("PUT", r"/api/settings", _pengaturan),
    ("PUT", r"/api/logo", lambda c: ("pengaturan", "%s mengganti logo toko" % c.A)),
    ("PUT", r"/api/promos", lambda c: ("pengaturan", "%s mengubah daftar promo" % c.A)),
    ("PUT", r"/api/qris", lambda c: ("pengaturan", "%s mengubah QRIS toko" % c.A, "warn")),
    ("POST", r"/api/license", lambda c: ("pengaturan", "%s memasukkan kode lisensi" % c.A)),
    ("PUT", r"/api/backup-target", lambda c: ("cadangan", "%s mengubah folder cadangan luar menjadi %s" % (c.A, B(_g(c.b, "dir", "") or "(dimatikan)")))),
    ("POST", r"/api/backups/run", lambda c: ("cadangan", "%s menjalankan cadangan harian sekarang" % c.A)),
    ("POST", r"/api/backup-target/run", lambda c: ("cadangan", "%s menjalankan salinan ke folder cadangan luar" % c.A)),
    ("POST", r"/api/restore", lambda c: ("cadangan", "%s memulihkan data dari berkas cadangan (JSON)" % c.A, "warn")),
    ("POST", r"/api/restore-db", lambda c: ("cadangan", "%s memulihkan database lengkap dari berkas" % c.A, "warn")),
    ("POST", r"/api/backups/file", lambda c: ("cadangan", "%s memulihkan database dari salinan harian %s" % (c.A, B(_g(c.b, "name", "?"))), "warn")),
    ("POST", r"/api/reset", lambda c: ("cadangan", "%s menghapus semua data toko (reset)" % c.A, "warn")),
]
ROUTES = [(m, re.compile(p), fn) for (m, p, fn) in ROUTES]

# rute yang butuh keadaan sebelum perubahan (tabel, kolom)
SEBELUM = [
    (re.compile(r"/api/products/(\d+)(?:/photo)?"), "SELECT name,cat,unit,cost,price,stock,barcode FROM products WHERE id=?"),
    (re.compile(r"/api/users/(\d+)"), "SELECT name,role,active FROM users WHERE id=?"),
    (re.compile(r"/api/customers/(\d+)"), "SELECT name FROM customers WHERE id=?"),
    (re.compile(r"/api/sales/(\d+)/void"), "SELECT total FROM sales WHERE id=?"),
    (re.compile(r"/api/svclog/(\d+)"), "SELECT kind,target,amount FROM svc_log WHERE id=?"),
    (re.compile(r"/api/biz/cash/(\d+)"), "SELECT kind,amount FROM biz_cash WHERE id=?"),
]


def sebelum(conn, method, path):
    """Ambil keadaan lama untuk rute ubah/hapus (dipakai menulis kalimat 'dari → menjadi')."""
    if method == "GET":
        return {}
    for rx, sql in SEBELUM:
        m = rx.fullmatch(path)
        if m:
            try:
                row = conn.execute(sql, (int(m.group(1)),)).fetchone()
                return dict(row) if row else {}
            except Exception:
                return {}
    return {}


def sesudah(conn, aktor, method, path, body, resp, before, ip):
    """Catat peristiwa untuk permintaan yang BERHASIL. Mengembalikan True bila ada yang dicatat."""
    if method == "GET":
        return False
    for mt, rx, fn in ROUTES:
        if mt != method:
            continue
        m = rx.fullmatch(path)
        if not m:
            continue
        try:
            if path == "/api/auth/login" and isinstance(resp, dict) and isinstance(resp.get("user"), dict):
                aktor = resp["user"]
            if path == "/api/auth/setup" and isinstance(resp, dict) and isinstance(resp.get("user"), dict):
                aktor = resp["user"]
            hasil = fn(Ctx(aktor, body, resp, m, before, conn))
        except Exception:
            return False
        if not hasil:
            return False
        kat, teks = hasil[0], hasil[1]
        level = hasil[2] if len(hasil) > 2 else "info"
        return catat(conn, aktor, teks, kat, level, ip)
    return False
