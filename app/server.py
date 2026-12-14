#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kasir Toko - server lokal (tanpa internet).
Hanya memakai pustaka bawaan Python: http.server + sqlite3.
Data disimpan di file  data/toko.db
"""
import base64
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse
from urllib.parse import parse_qs, urlparse

import lisensi
try:
    import nota
except ImportError:  # perbarui.py versi lama belum menyalin nota.py: jalankan perbarui.py sekali lagi
    nota = None
import ocr_topup
try:
    import aktivitas as akt
except ImportError:  # perbarui.py versi lama belum menyalin aktivitas.py
    akt = None

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "2.12.27"
DATA_DIR = os.path.join(BASE, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "cadangan")
DB_PATH = os.path.join(DATA_DIR, "toko.db")
INDEX_PATH = os.path.join(BASE, "index.html")
VENDOR_FILES = {"/vendor/gsap.min.js": "gsap.min.js", "/vendor/lenis.min.js": "lenis.min.js", "/vendor/motion.js": "motion.js"}
SEED_PATH = os.path.join(BASE, "seed.json")
CERT_DIR = os.path.join(DATA_DIR, "sertifikat")
HTTPS_INFO = {"httpsPort": None}  # diisi saat server HTTPS berjalan
LAN = {"https_only": False}      # diisi dari pengaturan: HP di Wi-Fi wajib memakai alamat https://

DEFAULT_SETTINGS = {
    "storeName": "Toko Saya", "lowStock": "3", "kasirPriceEdit": "0", "legacyTopup": "0",
    "feeEwallet": "5000", "feePulsa": "3000", "feePulsaHigh": "5000", "feeToken": "6000", "feeTransfer": "5000", "feeTarik": "5000",
    "storeInfo": "", "receiptFooter": "Terima kasih atas kunjungan Anda",
}
_backup_lock = threading.Lock()


class ApiError(Exception):
    def __init__(self, code, msg, **extra):
        Exception.__init__(self, msg)
        self.code, self.msg, self.extra = code, msg, extra


# ---------------------------------------------------------------- database
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(BACKUP_DIR, exist_ok=True)
    conn = db()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            cat TEXT NOT NULL DEFAULT 'Lainnya',
            unit TEXT NOT NULL DEFAULT 'pcs',
            cost INTEGER NOT NULL DEFAULT 0,
            price INTEGER NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            barcode TEXT
        );
        CREATE TABLE IF NOT EXISTS product_photos(
            product_id INTEGER PRIMARY KEY,
            mime TEXT NOT NULL,
            data BLOB NOT NULL,
            ver INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS purchases(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            supplier TEXT NOT NULL,
            total INTEGER NOT NULL DEFAULT 0,
            by_user TEXT
        );
        CREATE TABLE IF NOT EXISTS purchase_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            purchase_id INTEGER NOT NULL,
            product_id INTEGER,
            name TEXT NOT NULL,
            qty INTEGER NOT NULL,
            total INTEGER NOT NULL DEFAULT 0,
            cost INTEGER NOT NULL DEFAULT 0,
            price INTEGER NOT NULL DEFAULT 0,
            is_new INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS drawer(
            denom INTEGER PRIMARY KEY,
            cnt INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS drawer_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            by_user TEXT,
            before_total INTEGER NOT NULL,
            after_total INTEGER NOT NULL,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS product_units(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            factor INTEGER NOT NULL,
            price INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS damages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            product_id INTEGER,
            name TEXT NOT NULL,
            unit TEXT,
            qty INTEGER NOT NULL,
            cost INTEGER NOT NULL DEFAULT 0,
            reason TEXT NOT NULL,
            note TEXT,
            by_user TEXT,
            void_at INTEGER,
            void_by TEXT
        );
        CREATE TABLE IF NOT EXISTS loans(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            person TEXT NOT NULL,
            kind TEXT NOT NULL,
            amount INTEGER NOT NULL,
            note TEXT,
            by_user TEXT,
            void_at INTEGER,
            void_by TEXT
        );
        CREATE TABLE IF NOT EXISTS cash_entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            kind TEXT NOT NULL,
            category TEXT,
            amount INTEGER NOT NULL,
            note TEXT,
            by_user TEXT,
            void_at INTEGER,
            void_by TEXT
        );
        CREATE TABLE IF NOT EXISTS assets(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            cost INTEGER NOT NULL,
            buy_ts INTEGER NOT NULL,
            life_months INTEGER NOT NULL DEFAULT 36,
            note TEXT,
            by_user TEXT,
            void_at INTEGER,
            void_by TEXT
        );
        CREATE TABLE IF NOT EXISTS month_close(
            ym TEXT PRIMARY KEY,
            closed_at INTEGER NOT NULL,
            closed_by TEXT,
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shifts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name TEXT NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            sales_count INTEGER NOT NULL,
            sales_total INTEGER NOT NULL,
            opening INTEGER NOT NULL DEFAULT 0,
            counted INTEGER NOT NULL DEFAULT 0,
            diff INTEGER NOT NULL DEFAULT 0,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS sales(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time INTEGER NOT NULL,
            total INTEGER NOT NULL,
            paid INTEGER NOT NULL,
            change_amt INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sale_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
            product_id INTEGER,
            name TEXT NOT NULL,
            unit TEXT,
            price INTEGER NOT NULL,
            cost INTEGER NOT NULL DEFAULT 0,
            qty INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS customers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            note TEXT,
            created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS svc_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time INTEGER NOT NULL,
            kind TEXT NOT NULL,
            target TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            provider TEXT,
            note TEXT,
            customer_id INTEGER,
            by_user TEXT
        );
        CREATE TABLE IF NOT EXISTS biz_cash(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time INTEGER NOT NULL,
            kind TEXT NOT NULL,
            amount INTEGER NOT NULL,
            note TEXT,
            by_user TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_svc_time ON svc_log(time);
        CREATE INDEX IF NOT EXISTS idx_svc_target ON svc_log(target);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            role TEXT NOT NULL DEFAULT 'kasir',
            salt TEXT NOT NULL,
            pin_hash TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            weak INTEGER NOT NULL DEFAULT 0,
            created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS held(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT NOT NULL DEFAULT '',
            items TEXT NOT NULL,
            by TEXT,
            at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions(
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created INTEGER NOT NULL,
            last_seen INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sales_time ON sales(time);
        CREATE INDEX IF NOT EXISTS idx_items_sale ON sale_items(sale_id);
        """
    )
    migrate_schema(conn)
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    # Barang awal TIDAK diisi di sini lagi: pemilik memilih "contoh" atau "kosong" saat membuat akun pertama.
    # Database lama yang sudah punya produk ditandai selesai agar tidak pernah diisi ulang.
    if conn.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"] > 0:
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('seeded','1')")
    conn.close()


def migrate_schema(conn):
    """Migrasi aman untuk database lama (dibuat sebelum fitur barcode ada).
    Tidak pernah menghapus data yang sudah ada."""
    shc = [r["name"] for r in conn.execute("PRAGMA table_info(shifts)")]
    if shc and "loan_out" not in shc:
        conn.execute("ALTER TABLE shifts ADD COLUMN loan_out INTEGER NOT NULL DEFAULT 0")
    if shc and "loan_in" not in shc:
        conn.execute("ALTER TABLE shifts ADD COLUMN loan_in INTEGER NOT NULL DEFAULT 0")
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(products)")]
    if "barcode" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN barcode TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_products_barcode ON products(barcode) WHERE barcode IS NOT NULL"
    )
    scols = [r["name"] for r in conn.execute("PRAGMA table_info(sales)")]
    if "void_at" not in scols:
        conn.execute("ALTER TABLE sales ADD COLUMN void_at INTEGER")
    if "void_reason" not in scols:
        conn.execute("ALTER TABLE sales ADD COLUMN void_reason TEXT")
    if "cashier" not in scols:
        conn.execute("ALTER TABLE sales ADD COLUMN cashier TEXT")
    if "void_by" not in scols:
        conn.execute("ALTER TABLE sales ADD COLUMN void_by TEXT")
    if "req_key" not in scols:
        conn.execute("ALTER TABLE sales ADD COLUMN req_key TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sales_reqkey ON sales(req_key) WHERE req_key IS NOT NULL")
    for tbl, col, ddl in (("svc_log", "sell", "INTEGER"), ("svc_log", "cost", "INTEGER"), ("sale_items", "factor", "INTEGER NOT NULL DEFAULT 1"), ("purchase_items", "factor", "INTEGER NOT NULL DEFAULT 1"), ("purchase_items", "unit", "TEXT"), ("sales", "cash_in", "TEXT"), ("sales", "cash_out", "TEXT"), ("sales", "method", "TEXT"), ("sales", "pay_ref", "TEXT"), ("sales", "cash_adj", "INTEGER"), ("svc_log", "sale_id", "INTEGER"), ("shifts", "qris_total", "INTEGER NOT NULL DEFAULT 0")):
        cc = [r["name"] for r in conn.execute("PRAGMA table_info(%s)" % tbl)]
        if cc and col not in cc:
            conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (tbl, col, ddl))
    migrate_legacy_pin(conn)
    if akt:
        akt.siapkan(conn)
    if not conn.execute("SELECT 1 FROM settings WHERE key='lanAccess'").fetchone():
        # pemasangan lama (sudah ada akun) tetap seperti sebelumnya; pemasangan baru: hanya komputer ini
        has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('lanAccess',?)", ("1" if has_users else "0",))
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('lanHttpsOnly',?)", ("0" if has_users else "1",))


def seeded(conn):
    return conn.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone() is not None


def seed_products_tx(conn):
    """Isi barang contoh dari seed.json. Dipanggil di dalam transaksi yang sudah berjalan."""
    try:
        with open(SEED_PATH, encoding="utf-8") as f:
            items = json.load(f)
    except Exception:
        items = []
    for p in items:
        conn.execute(
            "INSERT INTO products(id,name,cat,unit,cost,price,stock,barcode) VALUES(?,?,?,?,?,?,?,?)",
            (p["id"], p["name"], p["cat"], p["unit"], p["cost"], p["price"], p["stock"], p.get("barcode")),
        )


def seed_products(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        seed_products_tx(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


KEEP_DAILY_DAYS = 30      # salinan harian disimpan 30 hari terakhir
KEEP_MONTHLY = 12         # ditambah satu salinan per bulan untuk 12 bulan terakhir
KEEP_SAFETY = 10          # salinan pengaman "sebelum-..." (sebelum pemulihan/reset) yang disimpan
DAILY_RE = re.compile(r"toko-(\d{8})\.db")
DAILY_REFRESH_SEC = 2 * 3600   # salinan harian ditimpa dengan keadaan terbaru paling cepat tiap 2 jam


def _prune_backups():
    files = sorted(f for f in os.listdir(BACKUP_DIR) if DAILY_RE.fullmatch(f))
    today = datetime.date.today()
    cutoff = today - datetime.timedelta(days=KEEP_DAILY_DAYS)
    monthly = {}
    valid = []
    for f in files:
        try:
            datetime.datetime.strptime(DAILY_RE.fullmatch(f).group(1), "%Y%m%d")
            valid.append(f)
        except ValueError:
            pass   # nama berkas bertanggal tidak sah: abaikan, jangan menggagalkan pembersihan
    files = valid
    for f in files:
        d = datetime.datetime.strptime(DAILY_RE.fullmatch(f).group(1), "%Y%m%d").date()
        if d >= cutoff:
            continue
        monthly.setdefault((d.year, d.month), f)   # yang paling awal di bulan itu
    keep_m = {v for _, v in sorted(monthly.items())[-KEEP_MONTHLY:]}
    for f in files:
        d = datetime.datetime.strptime(DAILY_RE.fullmatch(f).group(1), "%Y%m%d").date()
        if d < cutoff and f not in keep_m:
            try:
                os.remove(os.path.join(BACKUP_DIR, f))
            except OSError:
                pass
    safety = sorted((f for f in os.listdir(BACKUP_DIR) if f.startswith("sebelum-") and f.endswith(".db")),
                    key=lambda f: os.path.getmtime(os.path.join(BACKUP_DIR, f)))
    for f in safety[:-KEEP_SAFETY]:
        try:
            os.remove(os.path.join(BACKUP_DIR, f))
        except OSError:
            pass


def daily_backup(force=False):
    """Buat salinan database hari ini (toko-YYYYMMDD.db), periksa keutuhannya, catat statusnya.
    Dipanggil penjadwal tiap 10 menit dan setelah transaksi; selesai cepat bila salinan hari ini sudah ada."""
    with _backup_lock:
        name = "toko-%s.db" % datetime.date.today().strftime("%Y%m%d")
        target = os.path.join(BACKUP_DIR, name)
        baru = not os.path.exists(target)
        if not baru and not force:
            # Salinan hari ini diperbarui tiap >= 2 jam bila data berubah, supaya isinya tidak hanya keadaan awal hari
            try:
                umur = time.time() - os.path.getmtime(target)
                berubah = os.path.getmtime(target) < max(os.path.getmtime(p) for p in (DB_PATH, DB_PATH + "-wal") if os.path.exists(p))
            except (OSError, ValueError):
                umur, berubah = 0, False
            if umur < DAILY_REFRESH_SEC or not berubah:
                return None
        conn = db()
        try:
            tmp = target + ".tmp"
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
                dst = sqlite3.connect(tmp)
                try:
                    conn.backup(dst)
                    ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    dst.close()
                if ok != "ok":
                    raise RuntimeError("Salinan gagal pemeriksaan keutuhan: %s" % ok)
                os.replace(tmp, target)
                size = os.path.getsize(target)
                set_setting(conn, "dailyLastOk", int(time.time() * 1000))
                set_setting(conn, "dailyLastErr", "")
                set_setting(conn, "dailyLastName", name)
                set_setting(conn, "dailyLastSize", size)
                if akt and (baru or force):
                    akt.catat(conn, None, "Cadangan harian otomatis dibuat dan diperiksa: %s (%.1f MB)" % (akt.B(name), size / 1048576.0), "cadangan", "info", "", dedup=3600)
                _prune_backups()
                return True
            except Exception as e:
                traceback.print_exc()
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass
                set_setting(conn, "dailyLastErr", str(e)[:200])
                if akt:
                    akt.catat(conn, None, "Cadangan harian GAGAL dibuat: %s" % str(e)[:150], "cadangan", "warn", "", dedup=3600)
                return False
        finally:
            conn.close()


def auto_backup():
    """Salinan harian (bila belum ada) + salinan ke flashdisk/folder luar (bila diatur), di latar belakang."""
    try:
        daily_backup()
    except Exception:
        traceback.print_exc()
    threading.Thread(target=ext_backup, daemon=True).start()


LATEST_NAME = "toko-terbaru.db"


def latest_backup():
    """Salinan 'terbaru' (ditimpa tiap 30 menit bila data berubah): menyelamatkan pekerjaan hari ini bila terjadi error fatal."""
    with _backup_lock:
        target = os.path.join(BACKUP_DIR, LATEST_NAME)
        try:
            if os.path.exists(target) and os.path.getmtime(target) >= max(os.path.getmtime(p) for p in (DB_PATH, DB_PATH + "-wal") if os.path.exists(p)):
                return None
        except (OSError, ValueError):
            pass
        conn = db()
        try:
            tmp = target + ".tmp"
            dst = sqlite3.connect(tmp)
            try:
                conn.backup(dst)
                ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                dst.close()
            if ok == "ok":
                os.replace(tmp, target)
            elif os.path.exists(tmp):
                os.remove(tmp)
            return ok == "ok"
        except Exception:
            traceback.print_exc()
            return False
        finally:
            conn.close()


def daily_loop():
    """Penjadwal: pastikan salinan hari ini ada walau tidak ada transaksi (mis. komputer menyala semalaman)."""
    time.sleep(15)
    n = 0
    while True:
        try:
            daily_backup()
            if n % 3 == 0:
                latest_backup()
        except Exception:
            traceback.print_exc()
        n += 1
        time.sleep(600)


def list_backups():
    out = []
    try:
        names = sorted(os.listdir(BACKUP_DIR), reverse=True)
    except OSError:
        names = []
    for f in names:
        fp = os.path.join(BACKUP_DIR, f)
        if not (f.endswith(".db") and os.path.isfile(fp)):
            continue
        m = DAILY_RE.fullmatch(f)
        if f == LATEST_NAME:
            kind = "terbaru"
            label = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(fp)))
        elif m:
            kind = "harian"
            d = m.group(1)
            label = "%s-%s-%s" % (d[:4], d[4:6], d[6:])
        elif f.startswith("sebelum-"):
            kind = "pengaman"
            label = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(fp)))
        else:
            continue
        out.append({"name": f, "kind": kind, "date": label, "size": os.path.getsize(fp), "mtime": int(os.path.getmtime(fp) * 1000)})
    return out


# ---------------------------------------------------------------- pemulihan PIN pemilik
def _code_hash(code, salt):
    return hashlib.pbkdf2_hmac("sha256", re.sub(r"[^A-Z0-9]", "", str(code).upper()).encode(), bytes.fromhex(salt), PIN_ITER).hex()


def new_recovery_code(conn, uid):
    g = lambda: "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(4))
    code = "PL-%s-%s-%s" % (g(), g(), g())
    salt = secrets.token_hex(16)
    set_setting(conn, "recovery:%d" % uid, salt + "$" + _code_hash(code, salt))
    return code


def check_recovery(conn, uid, code):
    v = get_setting(conn, "recovery:%d" % uid)
    if not v or "$" not in v:
        return False
    salt, h = v.split("$", 1)
    try:
        return hmac.compare_digest(_code_hash(code, salt), h)
    except Exception:
        return False


def reset_nonce(conn):
    """Kode permintaan aktif (dipakai ulang sampai 3 hari agar tidak bisa dibatalkan orang iseng)."""
    v = get_setting(conn, "resetNonce") or ""
    try:
        n, ts = v.split("|")
        if time.time() - float(ts) < 3 * 86400:
            return n
    except ValueError:
        pass
    n = lisensi.new_nonce()
    set_setting(conn, "resetNonce", "%s|%d" % (n, time.time()))
    return n


# ---------------------------------------------------------------- tutup kasir (shift)
def shift_state(conn, name):
    """Penjualan kasir ini sejak tutup kasir terakhir (atau sejak 00.00 hari ini)."""
    now = int(time.time() * 1000)
    t = time.localtime()
    midnight = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)) * 1000)
    last = conn.execute("SELECT MAX(end_ms) FROM shifts WHERE user_name=?", (name,)).fetchone()[0] or 0
    start = last if last else midnight   # sejak tutup kasir terakhir (bukan tengah malam): penjualan hari sebelumnya yang belum ditutup ikut terhitung
    r = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(total),0) FROM sales WHERE cashier=? AND time>=? AND time<=? AND void_at IS NULL",
        (name, start, now)).fetchone()
    voids = conn.execute(
        "SELECT COUNT(*) FROM sales WHERE cashier=? AND time>=? AND time<=? AND void_at IS NOT NULL", (name, start, now)).fetchone()[0]
    items = conn.execute(
        "SELECT COALESCE(SUM(i.qty),0) FROM sale_items i JOIN sales s ON s.id=i.sale_id WHERE s.cashier=? AND s.time>=? AND s.time<=? AND s.void_at IS NULL",
        (name, start, now)).fetchone()[0]
    lo = conn.execute("SELECT COALESCE(SUM(amount),0) FROM loans WHERE kind='pinjam' AND ts>=? AND ts<=? AND void_at IS NULL AND by_user=?", (start, now, name)).fetchone()[0]
    li = conn.execute("SELECT COALESCE(SUM(amount),0) FROM loans WHERE kind='bayar' AND ts>=? AND ts<=? AND void_at IS NULL AND by_user=?", (start, now, name)).fetchone()[0]
    q = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(total),0) FROM sales WHERE cashier=? AND time>=? AND time<=? AND void_at IS NULL AND method='qris'",
        (name, start, now)).fetchone()
    # tarik tunai: uang tunai yang keluar dari laci (cash_adj) menggantikan nilai penjualan (biaya admin yang masuk lewat transfer)
    adj = conn.execute(
        "SELECT COALESCE(SUM(cash_adj - total),0) FROM sales WHERE cashier=? AND time>=? AND time<=? AND void_at IS NULL AND cash_adj IS NOT NULL",
        (name, start, now)).fetchone()[0]
    return {"start": start, "end": now, "count": r[0], "total": r[1], "items": items, "voids": voids, "loanOut": lo, "loanIn": li,
            "qrisCount": q[0], "qrisTotal": q[1], "cashTotal": r[1] - q[1] + adj}

# Tema bawaan toko: nama tema bawaan, atau "dark|light:" + 4 kode warna hex (latar,kartu,teks,aksen) tanpa tanda #.
THEME_RE = re.compile(r"(?:malam-tosca|arang-biru|hitam-pekat|putih-tosca|krem-hangat|mint-segar|(?:light|dark):[0-9a-f]{6}(?:,[0-9a-f]{6}){3})")

DAMAGE_REASONS = ("rusak", "kedaluwarsa", "hilang", "dipakai", "lainnya")


def damage_row(r):
    return {"id": r["id"], "ts": r["ts"], "productId": r["product_id"], "name": r["name"], "unit": r["unit"] or "", "qty": r["qty"],
            "cost": r["cost"], "loss": r["cost"] * r["qty"], "reason": r["reason"], "note": r["note"] or "", "by": r["by_user"] or "",
            "voidAt": r["void_at"], "voidBy": r["void_by"] or ""}


def damage_totals(conn, since, until):
    rows = conn.execute("SELECT * FROM damages WHERE ts>=? AND ts<? AND void_at IS NULL", (since, until)).fetchall()
    by = {}
    loss = qty = nocost = 0
    for r in rows:
        l = r["cost"] * r["qty"]
        loss += l
        qty += r["qty"]
        if not r["cost"]:
            nocost += 1
        o = by.setdefault(r["reason"], {"qty": 0, "loss": 0})
        o["qty"] += r["qty"]
        o["loss"] += l
    return {"loss": loss, "qty": qty, "count": len(rows), "noCost": nocost, "byReason": by}


def sales_trend(conn, tz_min=0):
    """Ringkasan per hari seluruh penjualan (tanpa transaksi batal) untuk grafik tren.
    tz_min = selisih zona waktu perangkat dari UTC dalam menit (WIB = 420)."""
    off = int(tz_min) * 60
    days = {}
    for r in conn.execute("SELECT date(s.time/1000+?, 'unixepoch') d, COUNT(DISTINCT s.id) tx, "
                          "COALESCE(SUM(i.price*i.qty),0) rev, "
                          "COALESCE(SUM(CASE WHEN i.cost>0 THEN i.price*i.qty ELSE 0 END),0) revk, "
                          "COALESCE(SUM(CASE WHEN i.cost>0 THEN i.cost*i.qty ELSE 0 END),0) cost "
                          "FROM sales s JOIN sale_items i ON i.sale_id=s.id WHERE s.void_at IS NULL GROUP BY d", (off,)):
        days[r["d"]] = {"d": r["d"], "tx": r["tx"], "rev": r["rev"], "profit": r["revk"] - r["cost"], "loss": 0}
    for r in conn.execute("SELECT date(ts/1000+?, 'unixepoch') d, COALESCE(SUM(cost*qty),0) l FROM damages WHERE void_at IS NULL GROUP BY d", (off,)):
        e = days.setdefault(r["d"], {"d": r["d"], "tx": 0, "rev": 0, "profit": 0, "loss": 0})
        e["loss"] = r["l"]
    return sorted(days.values(), key=lambda e: e["d"])


def loan_person_key(name):
    return " ".join((name or "").split()).lower()

def loan_summary(conn):
    """Sisa pinjaman per orang + total belum kembali (hanya catatan yang tidak dibatalkan)."""
    people = {}
    for r in conn.execute("SELECT person,kind,amount,ts FROM loans WHERE void_at IS NULL ORDER BY ts, id"):
        k = loan_person_key(r["person"])
        e = people.setdefault(k, {"person": r["person"], "out": 0, "paid": 0, "last": 0})
        e["person"] = r["person"]
        if r["kind"] == "pinjam": e["out"] += r["amount"]
        else: e["paid"] += r["amount"]
        e["last"] = max(e["last"], r["ts"])
    rows = []
    for e in people.values():
        e["balance"] = e["out"] - e["paid"]
        rows.append(e)
    rows.sort(key=lambda e: (-e["balance"], -e["last"]))
    return rows

# ---------------------------------------------------------------- lisensi
def get_setting(conn, k):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
    return r["value"] if r else None


def license_status(conn):
    """Status lisensi: licensed / trial / expired. Membuat ID pemasangan & awal masa uji bila belum ada."""
    iid = get_setting(conn, "installId")
    if not iid:
        iid = lisensi.new_install_id()
        set_setting(conn, "installId", iid)
    today = datetime.date.today()
    start = get_setting(conn, "trialStart")
    if not start:
        start = today.isoformat()
        set_setting(conn, "trialStart", start)
    out = {"installId": iid, "trialDays": lisensi.TRIAL_DAYS}
    key = get_setting(conn, "licenseKey")
    if key:
        p, err = lisensi.verify(key, iid, today)
        if p:
            out.update(state="licensed", toko=p.get("toko", ""), paket=p.get("paket", ""), berakhir=p.get("berakhir"))
            return out
        out["keyError"] = err
    try:
        used = (today - datetime.date.fromisoformat(start)).days
    except ValueError:
        used = 0
    left = lisensi.TRIAL_DAYS - max(0, used)
    out.update(state="trial" if left > 0 else "expired", daysLeft=max(0, left))
    return out


def require_license(conn):
    st = license_status(conn)
    if st["state"] == "expired":
        raise ApiError(402, "Masa uji coba habis. Pemilik perlu memasukkan kunci lisensi (menu Admin > Pengaturan > Lisensi).", license=True)

# ---------------------------------------------------------------- cadangan ke flashdisk / folder luar
EXT_KEEP = 14
EXT_NAME = re.compile(r"cadangan-kasir-\d{8}\.json")
_ext_lock = threading.Lock()
_ext_retry_at = 0.0


def set_setting(conn, k, v):
    conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))


def clean_dir(v):
    return str(v or "").strip().strip('"').strip("'").strip()[:300]


def friendly_os_error(e):
    if isinstance(e, PermissionError):
        return "Tidak boleh menulis ke folder itu."
    msg = str(e)
    if isinstance(e, OSError) and e.errno == 28:
        return "Ruang flashdisk penuh."
    return (msg or e.__class__.__name__)[:160]


def ext_backup(force=False):
    """Tulis salinan JSON (bisa dipulihkan lewat Admin > Pengaturan) ke folder
    cadangan luar. Maksimal sekali tiap 30 menit; gagal = dicoba lagi sebentar
    lagi dan dicatat supaya pemilik diberi peringatan."""
    global _ext_retry_at
    with _ext_lock:
        conn = db()
        try:
            d = clean_dir(get_settings(conn).get("backupDir", ""))
            if not d:
                return None
            now = time.time()
            if not force and now < _ext_retry_at:
                return None
            target = os.path.join(d, "cadangan-kasir-%s.json" % datetime.date.today().strftime("%Y%m%d"))
            if not force and os.path.exists(target) and now - os.path.getmtime(target) < 1800:
                return None
            try:
                if not os.path.isdir(d):
                    raise OSError("Folder tidak ditemukan. Mungkin flashdisk belum dicolok.")
                tmp = target + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(dump(conn), f, ensure_ascii=False)
                os.replace(tmp, target)
                for old in sorted(f for f in os.listdir(d) if EXT_NAME.fullmatch(f))[:-EXT_KEEP]:
                    os.remove(os.path.join(d, old))
                set_setting(conn, "backupLastOk", int(now * 1000))
                set_setting(conn, "backupLastErr", "")
                _ext_retry_at = 0.0
                return True
            except Exception as e:
                set_setting(conn, "backupLastErr", friendly_os_error(e))
                _ext_retry_at = now + 60
                return False
        finally:
            conn.close()


def ext_status(conn):
    s = get_settings(conn)
    try:
        last = int(s.get("backupLastOk") or 0)
    except ValueError:
        last = 0
    return {"dir": clean_dir(s.get("backupDir", "")), "lastOk": last, "lastErr": s.get("backupLastErr", "")}


def ext_loop():
    while True:
        time.sleep(600)
        try:
            ext_backup()
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------- transaksi tertahan (dipakai semua perangkat)
HELD_TTL_DAYS = 3


def held_list(conn):
    conn.execute("DELETE FROM held WHERE at<?", (int((time.time() - HELD_TTL_DAYS * 86400) * 1000),))
    out = []
    for r in conn.execute("SELECT id,label,items,by,at FROM held ORDER BY id"):
        try:
            items = json.loads(r["items"])
        except Exception:
            continue
        out.append({"id": r["id"], "label": r["label"], "items": items, "by": r["by"] or "", "at": r["at"]})
    return out


def held_add(conn, body, user):
    items = body.get("items")
    if not isinstance(items, list) or not items or len(items) > 300:
        raise ApiError(400, "Keranjang kosong")
    clean = []
    for it in items:
        try:
            pid, qty = int(it["id"]), int(it["qty"])
            if qty <= 0 or qty > 100000:
                raise ValueError
            row = {"id": pid, "qty": qty}
            if it.get("unit"):
                row["unit"] = str(it["unit"]).strip().lower()[:20]
            if it.get("price") is not None:
                pr = int(it["price"])
                if pr < 0 or pr > 100000000:
                    raise ValueError
                row["price"] = pr
        except Exception:
            raise ApiError(400, "Data keranjang tidak valid")
        clean.append(row)
    label = clean_text(body.get("label"), "Nama", 40, default="")
    cur = conn.execute("INSERT INTO held(label,items,by,at) VALUES(?,?,?,?)", (label, json.dumps(clean), user["name"], int(time.time() * 1000)))
    return cur.lastrowid


# ---------------------------------------------------------------- akun & sesi
ROLES = ("owner", "kasir", "mitra")   # mitra = pemilik usaha pulsa & token (pembukuan terpisah dari toko)
SESSION_TTL = 14 * 3600          # sesi habis bila 14 jam tidak dipakai
PIN_ITER = 120000
def weak_pin(pin, role):
    return pin in WEAK_PINS or (role in ("owner", "mitra") and len(pin) < 6)


WEAK_PINS = {"1234", "0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999",
             "123456", "654321", "12345", "123123", "4321", "000000", "111111", "12345678", "123456789"}
_fail_lock = threading.Lock()
_fails = {}                      # (ip, kunci) -> [waktu gagal terakhir...]


PIN_ITER_NEW = 600000            # pemasangan baru/PIN baru; salt 64 karakter = KDF baru, 32 karakter = lama


def hash_pin(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), PIN_ITER_NEW if len(salt) >= 64 else PIN_ITER).hex()


def new_salt():
    return secrets.token_hex(32)


def pin_min(role):
    return 6 if role in ("owner", "mitra") else 4   # akun yang memegang uang/laporan: minimal 6 angka


def clean_pin(v, minlen=4):
    pin = re.sub(r"\D", "", str(v if v is not None else ""))
    if not minlen <= len(pin) <= 9:
        raise ApiError(400, "PIN harus %d sampai 9 angka" % minlen)
    return pin


def make_user(conn, name, role, pin):
    name = clean_text(name, "Nama", 30, required=True)
    if role not in ROLES:
        raise ApiError(400, "Peran tidak valid")
    pin = clean_pin(pin, pin_min(role))
    if conn.execute("SELECT 1 FROM users WHERE name=?", (name,)).fetchone():
        raise ApiError(400, "Sudah ada pengguna dengan nama itu")
    salt = new_salt()
    cur = conn.execute(
        "INSERT INTO users(name,role,salt,pin_hash,active,weak,created) VALUES(?,?,?,?,1,?,?)",
        (name, role, salt, hash_pin(pin, salt), 1 if weak_pin(pin, role) else 0, int(time.time() * 1000)),
    )
    return cur.lastrowid


def set_user_pin(conn, uid, pin):
    row = conn.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
    pin = clean_pin(pin, pin_min(row["role"] if row else "kasir"))
    salt = new_salt()
    conn.execute("UPDATE users SET salt=?, pin_hash=?, weak=? WHERE id=?", (salt, hash_pin(pin, salt), 1 if weak_pin(pin, row["role"] if row else "kasir") else 0, uid))
    conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))


def check_pin(u, pin):
    try:
        return hmac.compare_digest(hash_pin(str(pin), u["salt"]), u["pin_hash"])
    except Exception:
        return False


def migrate_legacy_pin(conn):
    """Versi lama memakai satu PIN admin. Bila ada, jadikan akun 'Pemilik' supaya
    PIN yang sama tetap berlaku, lalu hapus PIN lama dari pengaturan."""
    row = conn.execute("SELECT value FROM settings WHERE key='pin'").fetchone()
    if not row:
        return
    old = re.sub(r"\D", "", row["value"] or "")
    if conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0 and 4 <= len(old) <= 9:
        make_user(conn, "Pemilik", "owner", old)
    conn.execute("DELETE FROM settings WHERE key='pin'")


def user_public(u):
    return {"id": u["id"], "name": u["name"], "role": u["role"]}


def throttle_check(ip, key):
    now = time.time()
    with _fail_lock:
        lst = [t for t in _fails.get((ip, key), []) if now - t < 300]
        _fails[(ip, key)] = lst
        if len(lst) >= 5:
            wait = int(300 - (now - lst[0])) + 1
            raise ApiError(429, "Terlalu banyak PIN salah. Coba lagi dalam %d detik." % min(wait, 300))


def throttle_fail(ip, key):
    with _fail_lock:
        _fails.setdefault((ip, key), []).append(time.time())
    time.sleep(0.4)


def throttle_ok(ip, key):
    with _fail_lock:
        _fails.pop((ip, key), None)


def new_session(conn, uid):
    token = secrets.token_hex(32)
    now = int(time.time())
    conn.execute("INSERT INTO sessions(token_hash,user_id,created,last_seen) VALUES(?,?,?,?)",
                 (hashlib.sha256(token.encode()).hexdigest(), uid, now, now))
    conn.execute("DELETE FROM sessions WHERE last_seen<?", (now - SESSION_TTL,))
    return token


def session_user(conn, token):
    if not token:
        return None
    th = hashlib.sha256(token.encode()).hexdigest()
    now = int(time.time())
    r = conn.execute(
        "SELECT u.id,u.name,u.role,u.weak,s.last_seen FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND u.active=1",
        (th,),
    ).fetchone()
    if not r or now - r["last_seen"] > SESSION_TTL:
        return None
    if now - r["last_seen"] > 60:
        conn.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, th))
    return r


def verify_owner_pin(conn, pin, ip):
    """Persetujuan pemilik (mis. kasir ingin mengubah harga). Mengembalikan nama pemilik."""
    throttle_check(ip, "owner-approve")
    for u in conn.execute("SELECT * FROM users WHERE role='owner' AND active=1").fetchall():
        if check_pin(u, pin):
            throttle_ok(ip, "owner-approve")
            return u["name"]
    throttle_fail(ip, "owner-approve")
    raise ApiError(403, "PIN pemilik salah")


def count_owners(conn, exclude=None):
    return conn.execute("SELECT COUNT(*) AS n FROM users WHERE role='owner' AND active=1 AND id<>?", (exclude if exclude is not None else -1,)).fetchone()["n"]


def list_users(conn):
    return [{"id": r["id"], "name": r["name"], "role": r["role"], "active": bool(r["active"])}
            for r in conn.execute("SELECT id,name,role,active FROM users ORDER BY role='owner' DESC, name")]


# ---------------------------------------------------------------- helpers
def to_int(v, label, minv=0, maxv=1_000_000_000_000):
    if isinstance(v, bool):
        raise ApiError(400, "%s tidak valid" % label)
    try:
        n = int(round(float(v)))
    except Exception:
        raise ApiError(400, "%s tidak valid" % label)
    if n < minv:
        raise ApiError(400, "%s tidak boleh kurang dari %d" % (label, minv))
    if n > maxv:
        raise ApiError(400, "%s terlalu besar" % label)
    return n


def clean_text(v, label, maxlen, required=False, default=""):
    s = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    if not s:
        if required:
            raise ApiError(400, "%s wajib diisi" % label)
        return default
    return s[:maxlen]


def clean_multiline(v, maxlen):
    """Teks beberapa baris (alamat toko di struk). Baris kosong dibuang."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in str(v if v is not None else "").replace("\r", "").split("\n")]
    return "\n".join(ln for ln in lines if ln)[:maxlen]


def get_settings(conn):
    s = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key,value FROM settings"):
        s[r["key"]] = r["value"]
    return s


def public_settings(s):
    try:
        low = int(s["lowStock"])
    except Exception:
        low = 3
    def fee(key):
        try:
            return max(0, int(s[key]))
        except Exception:
            return int(DEFAULT_SETTINGS[key])
    return {
        "storeName": s["storeName"], "lowStock": low, "kasirPriceEdit": s.get("kasirPriceEdit") == "1", "legacyTopup": s.get("legacyTopup") == "1", "defaultTheme": s.get("defaultTheme") or "", "menuOrder": [k for k in (s.get("menuOrder") or "").split(",") if k in MENU_KEYS], "lanAccess": s.get("lanAccess") == "1", "lanHttpsOnly": s.get("lanHttpsOnly") == "1",
        "storeInfo": s.get("storeInfo", ""), "viewMode": "foto" if s.get("viewMode") == "foto" else "ringkas", "receiptFooter": s.get("receiptFooter", ""),
        "logoV": hashlib.sha1((s.get("storeLogo") or "").encode()).hexdigest()[:10] if s.get("storeLogo") else "",
        "qris": bool(s.get("qrisImage")), "qrisName": s.get("qrisName", ""),
        "qrisV": hashlib.sha1((s.get("qrisImage") or "").encode()).hexdigest()[:10] if s.get("qrisImage") else "",
        "fees": {"ewallet": fee("feeEwallet"), "pulsa": fee("feePulsa"), "pulsaHigh": fee("feePulsaHigh"), "token": fee("feeToken"), "transfer": fee("feeTransfer"), "tarik": fee("feeTarik")},
    }


MENU_KEYS = ("masuk", "pinjaman", "tutup", "ringkasan", "produk", "riwayat", "laporan", "keuangan", "aktivitas", "pengaturan")   # halaman menu Admin yang urutannya bisa diatur


PRODUCT_COLS = ("id,name,cat,unit,cost,price,stock,barcode,"
                "COALESCE((SELECT ver FROM product_photos WHERE product_id=products.id),0) AS ph")


def product_dict(r):
    d = {k: r[k] for k in ("id", "name", "cat", "unit", "cost", "price", "stock", "barcode")}
    d["ph"] = r["ph"] if "ph" in r.keys() else 0
    return d


DENOMS = (100000, 50000, 20000, 10000, 5000, 2000, 1000)


def drawer_counts(conn):
    c = {d: 0 for d in DENOMS}
    for r in conn.execute("SELECT denom,cnt FROM drawer"):
        if r["denom"] in c:
            c[r["denom"]] = r["cnt"]
    return c


def drawer_total(c):
    return sum(d * n for d, n in c.items())


def clean_notes(raw, expect=None):
    """{"50000": 2, ...} -> {50000: 2}; None bila tidak valid / jumlahnya tidak sama dengan expect."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for k, v in raw.items():
        try:
            d, n = int(k), int(v)
        except Exception:
            return None
        if d not in DENOMS or n < 0 or n > 100000:
            return None
        if n:
            out[d] = n
    if expect is not None and drawer_total(out) != expect:
        return None
    return out


def greedy_notes(amount, counts=None):
    """Pecahan sederhana (terbesar dulu). Bila counts diberikan, dibatasi stok; sisa yang tak terpenuhi dikembalikan."""
    out, rem = {}, amount
    for d in DENOMS:
        n = rem // d
        if counts is not None:
            n = min(n, counts.get(d, 0))
        if n > 0:
            out[d] = n
            rem -= n * d
    return out, rem


def plan_change(counts, amount):
    """Saran kembalian yang menjaga keseimbangan laci: sedikit lembar, tetapi hemat pecahan yang hampir habis."""
    units = amount // 1000
    if units <= 0:
        return {}, 0
    if units > 1000:
        return greedy_notes(amount, counts)
    INF = float("inf")
    dp = [INF] * (units + 1)
    dp[0] = 0.0
    choices = []
    for d in DENOMS:
        v, cnt = d // 1000, counts.get(d, 0)
        nd = [INF] * (units + 1)
        ch = [0] * (units + 1)
        cost = [0.0]
        for j in range(1, min(cnt, units // v) + 1):
            cost.append(cost[-1] + 1 + 4.0 * j / (cnt + 1))
        for u in range(units + 1):
            for k in range(len(cost)):
                if k * v > u:
                    break
                c = dp[u - k * v]
                if c + cost[k] < nd[u] - 1e-9:
                    nd[u] = c + cost[k]
                    ch[u] = k
        dp = nd
        choices.append(ch)
    if dp[units] == INF:
        return greedy_notes(amount, counts)
    out, u = {}, units
    for i in range(len(DENOMS) - 1, -1, -1):
        k = choices[i][u]
        if k:
            out[DENOMS[i]] = k
        u -= k * (DENOMS[i] // 1000)
    return out, 0


def drawer_move(conn, add=None, sub=None):
    """Tambah/kurangi isi laci (tidak pernah di bawah 0)."""
    c = drawer_counts(conn)
    for d, n in (add or {}).items():
        c[d] += n
    for d, n in (sub or {}).items():
        c[d] = max(0, c[d] - n)
    for d, n in c.items():
        conn.execute("INSERT INTO drawer(denom,cnt) VALUES(?,?) ON CONFLICT(denom) DO UPDATE SET cnt=excluded.cnt", (d, n))
    return c


def attach_units(conn, plist, only=None):
    """Tambahkan 'units' (satuan kemasan: rak, ikat, dst) ke setiap produk."""
    um = {}
    for u in conn.execute("SELECT product_id,name,factor,price FROM product_units ORDER BY factor, id"):
        um.setdefault(u["product_id"], []).append({"name": u["name"], "factor": u["factor"], "price": u["price"]})
    for d in plist:
        d["units"] = um.get(d["id"], [])
    return plist


def one_product(conn, pid):
    return attach_units(conn, [product_dict(conn.execute("SELECT " + PRODUCT_COLS + " FROM products WHERE id=?", (pid,)).fetchone())])[0]


def clean_units(raw, base_unit):
    """Validasi satuan kemasan: [{name, factor (jumlah satuan dasar), price}]."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > 5:
        raise ApiError(400, "Satuan lain maksimal 5.")
    out, seen = [], {str(base_unit or "").lower()}
    for u in raw:
        if not isinstance(u, dict):
            raise ApiError(400, "Satuan tidak valid")
        name = clean_text(u.get("name"), "Nama satuan", 20, required=True).lower()
        if name in seen:
            raise ApiError(400, "Nama satuan \"%s\" dobel atau sama dengan satuan dasar." % name)
        seen.add(name)
        factor = to_int(u.get("factor"), "Isi satuan \"%s\"" % name, 2)
        price = to_int(u.get("price"), "Harga satuan \"%s\"" % name, 1)
        if factor > 100000 or price > 1000000000:
            raise ApiError(400, "Angka satuan \"%s\" terlalu besar" % name)
        out.append({"name": name, "factor": factor, "price": price})
    return out


def save_units(conn, pid, units):
    conn.execute("DELETE FROM product_units WHERE product_id=?", (pid,))
    for u in units:
        conn.execute("INSERT INTO product_units(product_id,name,factor,price) VALUES(?,?,?,?)", (pid, u["name"], u["factor"], u["price"]))


def unit_factor(conn, pid, unit_name):
    """(factor, harga satuan) bila unit_name adalah satuan kemasan produk; selain itu (1, None)."""
    if not unit_name or not pid:
        return 1, None
    r = conn.execute("SELECT factor,price FROM product_units WHERE product_id=? AND lower(name)=lower(?)", (pid, str(unit_name).strip())).fetchone()
    return (r["factor"], r["price"]) if r else (1, None)


def all_products(conn):
    return attach_units(conn, [product_dict(r) for r in conn.execute("SELECT " + PRODUCT_COLS + " FROM products ORDER BY id")])


def last_sale_no(conn):
    r = conn.execute("SELECT COALESCE(MAX(id),0) AS m FROM sales").fetchone()
    seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='sales'").fetchone()
    return max(r["m"], seq["seq"] if seq else 0)


def load_sales(conn, since=None, limit=2000, until=None, include_void=False):
    q = "SELECT id,time,total,paid,change_amt,void_at,void_reason,cashier,void_by,method,pay_ref,cash_adj FROM sales"
    args, where = [], []
    if not include_void:
        where.append("void_at IS NULL")
    if since:
        where.append("time>=?")
        args.append(since)
    if until:
        where.append("time<?")
        args.append(until)
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY id DESC"
    if limit:
        q += " LIMIT ?"
        args.append(limit)
    rows = conn.execute(q, args).fetchall()
    if not rows:
        return []
    items = {}
    for it in conn.execute(
        "SELECT sale_id,product_id,name,unit,price,cost,qty,factor FROM sale_items WHERE sale_id BETWEEN ? AND ? ORDER BY id",
        (rows[-1]["id"], rows[0]["id"]),
    ):
        items.setdefault(it["sale_id"], []).append(
            {"id": it["product_id"], "name": it["name"], "unit": it["unit"], "price": it["price"], "cost": it["cost"], "qty": it["qty"], "factor": it["factor"] or 1}
        )
    out = []
    for r in rows:
        t = {"no": r["id"], "time": r["time"], "total": r["total"], "paid": r["paid"], "change": r["change_amt"], "items": items.get(r["id"], [])}
        if r["cashier"]:
            t["cashier"] = r["cashier"]
        if r["method"] == "qris":
            t["method"] = "qris"
            if r["pay_ref"]:
                t["payRef"] = r["pay_ref"]
        if r["cash_adj"] is not None:
            t["cashAdj"] = r["cash_adj"]
        if r["void_at"]:
            t["voidAt"] = r["void_at"]
            t["voidReason"] = r["void_reason"] or ""
            if r["void_by"]:
                t["voidBy"] = r["void_by"]
        out.append(t)
    return out


def clean_product(d, existing=None):
    """Validasi data produk. existing=dict produk lama untuk update sebagian."""
    e = existing or {}
    name = clean_text(d.get("name", e.get("name")), "Nama barang", 200, required=True)
    barcode = clean_text(d.get("barcode", e.get("barcode")), "Barcode", 64, default="")
    return {
        "name": name,
        "cat": clean_text(d.get("cat", e.get("cat")), "Kategori", 60, default="Lainnya"),
        "unit": clean_text(d.get("unit", e.get("unit")), "Satuan", 20, default="pcs").lower(),
        "cost": to_int(d.get("cost", e.get("cost", 0)), "Harga modal"),
        "price": to_int(d.get("price", e.get("price")), "Harga jual", 1),
        "stock": to_int(d.get("stock", e.get("stock", 0)), "Stok"),
        "barcode": barcode or None,
    }


def check_duplicate(conn, name, pid=None):
    r = conn.execute(
        "SELECT id FROM products WHERE lower(name)=lower(?) AND id<>?", (name, pid if pid is not None else -1)
    ).fetchone()
    if r:
        raise ApiError(400, "Sudah ada barang dengan nama yang sama.")


def check_duplicate_barcode(conn, barcode, pid=None):
    if not barcode:
        return
    r = conn.execute(
        "SELECT id,name FROM products WHERE barcode=? AND id<>?", (barcode, pid if pid is not None else -1)
    ).fetchone()
    if r:
        raise ApiError(400, "Barcode ini sudah dipakai oleh barang \"%s\"." % r["name"])


def purchase_list(conn, limit=60):
    rows = conn.execute("SELECT * FROM purchases ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        items = conn.execute("SELECT name,qty,total,cost,price,is_new,unit,factor FROM purchase_items WHERE purchase_id=? ORDER BY id", (r["id"],)).fetchall()
        out.append({"id": r["id"], "ts": r["ts"], "supplier": r["supplier"], "total": r["total"], "by": r["by_user"] or "",
                    "items": [{"name": i["name"], "qty": i["qty"], "total": i["total"], "cost": i["cost"], "price": i["price"], "isNew": bool(i["is_new"]), "unit": i["unit"] or "", "factor": i["factor"] or 1} for i in items]})
    return out


def commit_purchase(conn, body, user):
    supplier = clean_text(body.get("supplier"), "Nama toko/supplier", 80, required=True)
    items = body.get("items")
    if not isinstance(items, list) or not items:
        raise ApiError(400, "Belum ada barang di nota.")
    if len(items) > 600:
        raise ApiError(400, "Terlalu banyak baris (maksimal 600).")
    upd_cost, upd_price = bool(body.get("updateCost", True)), bool(body.get("updatePrice", True))
    ts = int(time.time() * 1000)
    d = str(body.get("date") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        try:
            ts = int(datetime.datetime.strptime(d, "%Y-%m-%d").replace(hour=12).timestamp() * 1000)
        except ValueError:
            pass
    plan, new_names = [], set()
    for n, it in enumerate(items, 1):
        if not isinstance(it, dict):
            raise ApiError(400, "Baris %d tidak valid." % n)
        name = clean_text(it.get("name"), "Nama barang baris %d" % n, 200, required=True)
        qty = to_int(it.get("qty"), "Jumlah \"%s\"" % name, 1)
        total = to_int(it.get("total", 0), "Total harga \"%s\"" % name)
        price = to_int(it.get("price", 0), "Harga jual \"%s\"" % name)
        if qty > 1000000 or total > 10000000000 or price > 1000000000:
            raise ApiError(400, "Angka pada \"%s\" terlalu besar." % name)
        pid = it.get("id")
        factor = 1
        units_in = None
        if pid not in (None, "", 0):
            p = conn.execute("SELECT id,name,cost,price,stock,unit FROM products WHERE id=?", (int(pid),)).fetchone()
            if not p:
                raise ApiError(400, "Barang \"%s\" sudah tidak ada di database. Pilih ulang atau tambahkan sebagai barang baru." % name)
            ut = str(it.get("unit") or "").strip().lower()
            if "units" in it and it.get("units") is not None:
                units_in = clean_units(it.get("units"), p["unit"])   # satuan diatur langsung dari nota
                if ut and ut != (p["unit"] or "").lower():
                    hit = [x for x in units_in if x["name"] == ut]
                    if not hit:
                        raise ApiError(400, "Satuan beli \"%s\" untuk \"%s\" tidak ada di daftar satuan." % (ut, name))
                    factor = hit[0]["factor"]
            elif ut and ut != (p["unit"] or "").lower():
                factor, _ = unit_factor(conn, p["id"], ut)   # beli per ikat/rak: stok masuk = jumlah x isi
        if qty * factor > 10000000:
            raise ApiError(400, "Angka pada \"%s\" terlalu besar." % name)
        cost = int(round(total / (qty * factor))) if total else 0   # harga modal per satuan dasar
        row = {"name": name, "qty": qty, "total": total, "cost": cost, "price": price, "factor": factor, "unit": str(it.get("unit") or "").strip().lower()[:20]}
        if pid not in (None, "", 0):
            row["p"], row["new"] = p, None
        else:
            if price < 1:
                raise ApiError(400, "Isi harga jual untuk barang baru \"%s\"." % name)
            base_u = str(it.get("baseUnit") or it.get("unit") or "").strip().lower()[:20]
            ut = str(it.get("unit") or "").strip().lower()
            units_in = clean_units(it.get("units"), base_u)
            if ut and base_u and ut != base_u:
                hit = [x for x in units_in if x["name"] == ut]
                if not hit:
                    raise ApiError(400, "Satuan beli \"%s\" untuk \"%s\" tidak ada di daftar satuan." % (ut, name))
                factor = hit[0]["factor"]
                if qty * factor > 10000000:
                    raise ApiError(400, "Angka pada \"%s\" terlalu besar." % name)
                cost = int(round(total / (qty * factor))) if total else 0
                row["cost"], row["factor"] = cost, factor
            nd = clean_product({"name": name, "cat": it.get("cat"), "unit": base_u or it.get("unit"), "cost": cost, "price": price, "stock": qty * factor, "barcode": it.get("barcode")})
            check_duplicate(conn, nd["name"])
            check_duplicate_barcode(conn, nd["barcode"])
            if nd["name"].lower() in new_names:
                raise ApiError(400, "Barang baru \"%s\" muncul dua kali di nota ini. Gabungkan jadi satu baris." % nd["name"])
            new_names.add(nd["name"].lower())
            row["p"], row["new"] = None, nd
        row["units"] = units_in
        plan.append(row)
    created = updated = 0
    grand = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute("INSERT INTO purchases(ts,supplier,total,by_user) VALUES(?,?,0,?)", (ts, supplier, user["name"]))
        pur = cur.lastrowid
        for r in plan:
            grand += r["total"]
            if r["new"]:
                nd = r["new"]
                c = conn.execute("INSERT INTO products(name,cat,unit,cost,price,stock,barcode) VALUES(?,?,?,?,?,?,?)",
                                 (nd["name"], nd["cat"], nd["unit"], nd["cost"], nd["price"], nd["stock"], nd["barcode"]))
                pid, created = c.lastrowid, created + 1
                if r.get("units"):
                    save_units(conn, pid, r["units"])
            else:
                p = r["p"]
                pid, updated = p["id"], updated + 1
                new_cost = r["cost"] if (upd_cost and r["cost"] > 0) else p["cost"]
                new_price = r["price"] if (upd_price and r["price"] > 0 and r["factor"] == 1) else p["price"]
                conn.execute("UPDATE products SET stock=stock+?, cost=?, price=? WHERE id=?", (r["qty"] * r["factor"], new_cost, new_price, pid))
                if r.get("units") is not None:
                    save_units(conn, pid, r["units"])
            conn.execute("INSERT INTO purchase_items(purchase_id,product_id,name,qty,total,cost,price,is_new,unit,factor) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (pur, pid, r["name"], r["qty"], r["total"], r["cost"], r["price"], 1 if r["new"] else 0, r["unit"], r["factor"]))
        conn.execute("UPDATE purchases SET total=? WHERE id=?", (grand, pur))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"id": pur, "created": created, "updated": updated, "total": grand}


def get_promos(conn):
    try:
        v = json.loads(get_setting(conn, "promos") or "[]")
    except Exception:
        return []
    out = []
    for x in v if isinstance(v, list) else []:
        try:
            out.append({"id": int(x["id"]), "buyId": int(x["buyId"]), "buyQty": max(1, int(x["buyQty"])), "giftId": int(x["giftId"]),
                        "giftQty": max(1, int(x["giftQty"])), "repeat": bool(x.get("repeat", True)), "active": bool(x.get("active", True))})
        except Exception:
            continue
    return out


def get_promos_raw(s):
    try:
        v = json.loads(s.get("promos") or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def clean_promos(conn, lst):
    if not isinstance(lst, list) or len(lst) > 50:
        raise ApiError(400, "Daftar promo tidak valid (maksimal 50)")
    out, nid = [], 1
    for x in lst:
        try:
            buy, gift = int(x["buyId"]), int(x["giftId"])
            bq, gq = int(x["buyQty"]), int(x["giftQty"])
        except Exception:
            raise ApiError(400, "Data promo tidak lengkap")
        if bq < 1 or gq < 1 or bq > 1000 or gq > 1000:
            raise ApiError(400, "Jumlah promo harus antara 1 dan 1000")
        for pid in (buy, gift):
            if not conn.execute("SELECT 1 FROM products WHERE id=?", (pid,)).fetchone():
                raise ApiError(400, "Barang untuk promo tidak ditemukan")
        out.append({"id": nid, "buyId": buy, "buyQty": bq, "giftId": gift, "giftQty": gq, "repeat": bool(x.get("repeat", True)), "active": bool(x.get("active", True))})
        nid += 1
    return out


def sale_again(conn, key):
    """Permintaan yang sama dikirim dua kali (klik ganda / jaringan lambat): kembalikan transaksi
    yang sudah tercatat, jangan buat transaksi baru."""
    r = conn.execute("SELECT id,time,total,paid,change_amt,cashier,method,cash_out FROM sales WHERE req_key=?", (key,)).fetchone()
    if not r:
        return None
    items = [{"id": i["product_id"], "name": i["name"], "unit": i["unit"], "price": i["price"], "cost": i["cost"], "qty": i["qty"], "factor": i["factor"] or 1}
             for i in conn.execute("SELECT product_id,name,unit,price,cost,qty,factor FROM sale_items WHERE sale_id=? ORDER BY id", (r["id"],))]
    try:
        chg = {str(k): v for k, v in json.loads(r["cash_out"] or "{}").items()}
    except Exception:
        chg = {}
    return {"sale": {"no": r["id"], "time": r["time"], "total": r["total"], "paid": r["paid"], "change": r["change_amt"], "items": items,
                     "cashier": r["cashier"] or "", "method": r["method"] or "tunai", "changeNotes": chg, "changeShort": 0},
            "products": all_products(conn), "drawer": {str(k): v for k, v in drawer_counts(conn).items()}, "duplicate": True}


def create_sale(conn, body, user=None, price_ok=True):
    items = body.get("items")
    if not isinstance(items, list) or not items:
        raise ApiError(400, "Keranjang kosong")
    paid = to_int(body.get("paid"), "Uang diterima")
    method = "qris" if str(body.get("method") or "").strip().lower() == "qris" else "tunai"
    pay_ref = re.sub(r"[^0-9A-Za-z]", "", str(body.get("payRef") or ""))[:8] if method == "qris" else ""
    merged, override = {}, {}
    for it in items:
        try:
            q0 = it["qty"]
            if isinstance(q0, bool) or (isinstance(q0, float) and q0 != int(q0)):
                raise ValueError("qty")
            pid, qty = int(it["id"]), int(q0)
        except Exception:
            raise ApiError(400, "Data keranjang tidak valid")
        if qty <= 0 or qty > 1_000_000:
            raise ApiError(400, "Jumlah barang tidak valid")
        un = str(it.get("unit") or "").strip().lower()[:20]   # satuan kemasan yang dijual (kosong = satuan dasar)
        key = (pid, un)
        merged[key] = merged.get(key, 0) + qty
        if it.get("price") is not None:  # harga diubah kasir (tawar-menawar/grosir)
            try:
                pr = int(it["price"])
            except Exception:
                raise ApiError(400, "Harga tidak valid")
            if pr < 0 or pr > 100000000:
                raise ApiError(400, "Harga tidak valid")
            override[key] = pr
    if override and not price_ok:
        raise ApiError(403, "Ubah harga perlu persetujuan pemilik", needApproval=True)
    req_key = re.sub(r"[^A-Za-z0-9\-]", "", str(body.get("key") or ""))[:64] or None
    if req_key:
        dup = sale_again(conn, req_key)
        if dup:
            return dup
    conn.execute("BEGIN IMMEDIATE")
    try:
        lines, total, need = [], 0, {}
        for (pid, un), qty in merged.items():
            r = conn.execute("SELECT " + PRODUCT_COLS + " FROM products WHERE id=?", (pid,)).fetchone()
            if not r:
                raise ApiError(409, "Ada barang yang sudah dihapus dari daftar", products=all_products(conn))
            factor, uprice = 1, None
            if un and un != (r["unit"] or "").lower():
                factor, uprice = unit_factor(conn, pid, un)
                if factor == 1:
                    raise ApiError(409, "Satuan %s untuk %s sudah tidak ada. Muat ulang halaman." % (un, r["name"]), products=all_products(conn))
            need[pid] = need.get(pid, 0) + qty * factor
            if r["stock"] < need[pid]:
                raise ApiError(409, "Stok %s tinggal %d %s" % (r["name"], r["stock"], r["unit"]), products=all_products(conn))
            unit_price = override.get((pid, un), uprice if uprice is not None else r["price"])
            lines.append((r, qty, unit_price, factor, un if factor > 1 else (r["unit"] or ""), False))
            total += unit_price * qty
        gift_short = 0
        for pr in get_promos(conn):   # promo beli X gratis Y: hadiah otomatis, harga 0, stok & modal tetap tercatat
            if not pr["active"]:
                continue
            times = need.get(pr["buyId"], 0) // pr["buyQty"]
            if times <= 0:
                continue
            if not pr["repeat"]:
                times = 1
            want = times * pr["giftQty"]
            g = conn.execute("SELECT " + PRODUCT_COLS + " FROM products WHERE id=?", (pr["giftId"],)).fetchone()
            if not g:
                continue
            give = min(want, max(0, g["stock"] - need.get(g["id"], 0)))
            gift_short += want - give
            if give > 0:
                need[g["id"]] = need.get(g["id"], 0) + give
                lines.append((g, give, 0, 1, g["unit"] or "", True))
        if method != "qris" and paid < total:
            raise ApiError(400, "Uang diterima kurang dari total (harga mungkin baru berubah)", products=all_products(conn))
        now = int(time.time() * 1000)
        if method == "qris":   # uang masuk lewat rekening/e-wallet: tidak menyentuh laci, tidak ada kembalian
            paid = total
            paid_notes, chg_notes, short = {}, {}, 0
        else:
            paid_notes = clean_notes(body.get("received"), paid // 1000 * 1000) or greedy_notes(paid // 1000 * 1000)[0]
            chg_floor = (paid - total) // 1000 * 1000
            have = drawer_counts(conn)
            for d_, n_ in paid_notes.items():
                have[d_] += n_
            chg_notes = clean_notes(body.get("changeNotes"), chg_floor)
            if chg_notes is not None and any(n_ > have[d_] for d_, n_ in chg_notes.items()):
                chg_notes = None   # kasir memilih lembar yang tidak ada di laci -> pakai rencana server
            short = 0
            if chg_notes is None:
                chg_notes, short = plan_change(have, chg_floor)
        cur = conn.execute("INSERT INTO sales(time,total,paid,change_amt,cashier,cash_in,cash_out,method,req_key,pay_ref) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (now, total, paid, paid - total, user["name"] if user else None, json.dumps(paid_notes), json.dumps(chg_notes), method, req_key, pay_ref or None))
        sale_id = cur.lastrowid
        new_counts = drawer_move(conn, paid_notes, chg_notes)
        sale_items, changed = [], []
        for r, qty, unit_price, factor, uname, is_gift in lines:
            conn.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty * factor, r["id"]))
            nm = r["name"] if factor == 1 else "%s (%s)" % (r["name"], uname)
            if is_gift:
                nm += " (GRATIS)"
            conn.execute(
                "INSERT INTO sale_items(sale_id,product_id,name,unit,price,cost,qty,factor) VALUES(?,?,?,?,?,?,?,?)",
                (sale_id, r["id"], nm, uname, unit_price, r["cost"] * factor, qty, factor),
            )
            sale_items.append({"id": r["id"], "name": nm, "unit": uname, "price": unit_price, "cost": r["cost"] * factor, "qty": qty, "factor": factor})
            if r["id"] not in changed:
                changed.append(r["id"])
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        dup = sale_again(conn, req_key) if req_key else None
        if dup:
            return dup
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise
    products = attach_units(conn, [product_dict(conn.execute("SELECT " + PRODUCT_COLS + " FROM products WHERE id=?", (i,)).fetchone()) for i in changed])
    auto_backup()
    return {
        "sale": {"no": sale_id, "time": now, "total": total, "paid": paid, "change": paid - total, "items": sale_items, "cashier": user["name"] if user else "", "method": method, "giftShort": gift_short,
                 "changeNotes": {str(k): v for k, v in chg_notes.items()}, "changeShort": short},
        "products": products,
        "drawer": {str(k): v for k, v in new_counts.items()},
    }


def void_sale(conn, no, reason, by=None):
    """Membatalkan transaksi: stok barang dikembalikan, transaksi ditandai batal
    (tidak dihapus) dan tidak dihitung di laporan."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        sale = conn.execute("SELECT id,void_at,cash_in,cash_out FROM sales WHERE id=?", (no,)).fetchone()
        if not sale:
            raise ApiError(404, "Transaksi tidak ditemukan")
        if sale["void_at"]:
            raise ApiError(409, "Transaksi ini sudah dibatalkan")
        for it in conn.execute("SELECT product_id,qty,factor FROM sale_items WHERE sale_id=?", (no,)).fetchall():
            if it["product_id"] is not None:  # layanan (top up dll) tidak punya stok
                conn.execute("UPDATE products SET stock=stock+? WHERE id=?", (it["qty"] * (it["factor"] or 1), it["product_id"]))
        conn.execute("UPDATE sales SET void_at=?, void_reason=?, void_by=? WHERE id=?", (int(time.time() * 1000), reason, by, no))
        try:   # uang kembali ke pelanggan: lembar yang diterima keluar dari laci, kembalian masuk lagi
            if sale["cash_in"] or sale["cash_out"]:
                drawer_move(conn, clean_notes(json.loads(sale["cash_out"] or "{}")) or {}, clean_notes(json.loads(sale["cash_in"] or "{}")) or {})
        except Exception:
            pass
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    auto_backup()
    return {"ok": True, "products": all_products(conn)}


def favorites(conn, days=30, limit=12):
    """Barang yang paling sering dibeli (jumlah transaksi), tidak termasuk layanan dan transaksi batal.
    Hanya barang yang stoknya masih ada."""
    since = int((time.time() - days * 86400) * 1000)
    rows = conn.execute(
        """SELECT si.product_id AS pid, COUNT(DISTINCT si.sale_id) AS n, SUM(si.qty) AS q
           FROM sale_items si JOIN sales s ON s.id=si.sale_id JOIN products p ON p.id=si.product_id
           WHERE s.time>=? AND s.void_at IS NULL AND si.product_id IS NOT NULL AND p.stock>0
           GROUP BY si.product_id ORDER BY n DESC, q DESC, si.product_id LIMIT ?""",
        (since, limit),
    ).fetchall()
    return [r["pid"] for r in rows]


# ---------- Buku pulsa & token (catatan saja) + data pelanggan ----------
SVC_KINDS = {"pulsa": "Pulsa", "ewallet": "E-wallet", "token": "Token listrik", "transfer": "Transfer", "tarik": "Tarik tunai", "lainnya": "Lainnya"}


def norm_target(v):
    t = re.sub(r"[\s\-\.]", "", str(v or ""))
    if t.startswith("+62"):
        t = "0" + t[3:]
    elif t.startswith("62") and len(t) > 9 and t.isdigit():
        t = "0" + t[2:]
    return t[:30]


def svc_row(r, biz=False):
    sell = r["sell"] if r["sell"] is not None else r["amount"]
    cost = r["cost"] if r["cost"] is not None else r["amount"]
    d = {"id": r["id"], "time": r["time"], "kind": r["kind"], "target": r["target"], "amount": r["amount"], "sell": sell, "provider": r["provider"] or "",
         "note": r["note"] or "", "customerId": r["customer_id"], "customer": (r["cname"] if "cname" in r.keys() else "") or "", "by": r["by_user"] or ""}
    if biz:
        d["cost"] = cost
        d["profit"] = sell - cost
    return d


def svc_last_price(conn, kind, provider, amount):
    r = conn.execute("SELECT sell, cost FROM svc_log WHERE kind=? AND lower(COALESCE(provider,''))=lower(?) AND amount=? AND cost IS NOT NULL ORDER BY time DESC, id DESC LIMIT 1",
                     (kind, provider or "", amount)).fetchone()
    return (r["sell"], r["cost"]) if r else (None, None)


def cust_find_or_create(conn, name, target, cust_id=None):
    """Pelanggan untuk catatan ini: id yang dipilih, atau nama persis yang sama, atau nomor yang pernah dicatat; kosong bila tanpa nama."""
    if cust_id:
        r = conn.execute("SELECT id FROM customers WHERE id=?", (int(cust_id),)).fetchone()
        if r:
            return r["id"]
    name = clean_text(name, "Nama pelanggan", 60)
    if not name:
        return None
    r = conn.execute("SELECT id FROM customers WHERE lower(name)=lower(?) ORDER BY id LIMIT 1", (name,)).fetchone()
    if r:
        return r["id"]
    cur = conn.execute("INSERT INTO customers(name,phone,note,created) VALUES(?,?,?,?)", (name, target, "", int(time.time() * 1000)))
    return cur.lastrowid


def svc_clean(conn, body, user):
    kind = str(body.get("kind", "pulsa"))
    if kind not in SVC_KINDS:
        raise ApiError(400, "Jenis tidak valid")
    target = norm_target(body.get("target"))
    if not target:
        raise ApiError(400, "Nomor tujuan wajib diisi")
    amount = to_int(body.get("amount", 0) or 0, "Nominal")
    if amount > 100_000_000:
        raise ApiError(400, "Nominal terlalu besar")
    provider = clean_text(body.get("provider"), "Operator", 30)
    note = clean_text(body.get("note"), "Keterangan", 120)
    try:
        t = int(body.get("time") or 0) or int(time.time() * 1000)
    except (TypeError, ValueError):
        raise ApiError(400, "Tanggal tidak valid")
    if t < 1577836800000 or t > int(time.time() * 1000) + 86400000:   # sebelum 2020 atau lebih dari besok
        raise ApiError(400, "Tanggal di luar rentang yang wajar")
    if len(re.sub(r"[\s\-\.]", "", str(body.get("target") or ""))) > 30:
        raise ApiError(400, "Nomor tujuan terlalu panjang")
    biz = user and user["role"] in ("owner", "mitra")
    last_sell, last_cost = svc_last_price(conn, kind, provider, amount)
    sell = to_int(body["sell"], "Dibayar pelanggan") if body.get("sell") not in (None, "") else (last_sell if last_sell is not None else amount)
    if biz and body.get("cost") not in (None, ""):
        cost = to_int(body["cost"], "Modal")
    else:   # kasir tidak mengisi modal: pakai modal terakhir untuk jenis, operator, dan nominal yang sama
        cost = last_cost if last_cost is not None else amount
    if sell > 100_000_000 or cost > 100_000_000:
        raise ApiError(400, "Nilai terlalu besar")
    cid = cust_find_or_create(conn, body.get("customerName"), target, body.get("customerId"))
    return kind, target, amount, provider, note, t, cid, sell, cost


def svc_list(conn, ym, q="", biz=False):
    y, m0 = ym_parse(ym)
    a, b = month_bounds(y, m0)
    rows = conn.execute("SELECT l.*, c.name AS cname FROM svc_log l LEFT JOIN customers c ON c.id=l.customer_id WHERE l.time>=? AND l.time<? ORDER BY l.time, l.id", (a, b)).fetchall()
    items = [svc_row(r, biz) for r in rows]
    for i, x in enumerate(items):
        x["no"] = i + 1
    q = (q or "").strip().lower()
    if q:
        items = [x for x in items if q in x["target"].lower() or q in x["customer"].lower() or q in x["provider"].lower() or q in x["note"].lower()]
    by = {}
    for x in items:
        d = by.setdefault(x["kind"], {"count": 0, "total": 0, "sell": 0, "cost": 0, "profit": 0})
        d["count"] += 1; d["total"] += x["amount"]; d["sell"] += x["sell"]
        if biz:
            d["cost"] += x["cost"]; d["profit"] += x["profit"]
    out = {"ym": ym, "label": ym_label(ym), "items": items, "count": len(items), "total": sum(x["amount"] for x in items), "sell": sum(x["sell"] for x in items), "byKind": by}
    if biz:
        out["cost"] = sum(x["cost"] for x in items)
        out["profit"] = out["sell"] - out["cost"]
    else:
        for d in by.values():
            d.pop("cost", None); d.pop("profit", None)
    return out


BIZ_KINDS = {"modal": "Tambah modal", "tarik_untung": "Ambil untung", "tarik_modal": "Tarik modal"}


def biz_totals(conn):
    r = conn.execute("SELECT COALESCE(SUM(COALESCE(sell,amount)-COALESCE(cost,amount)),0) AS p, COALESCE(SUM(COALESCE(sell,amount)),0) AS s FROM svc_log").fetchone()
    profit = r["p"]
    def tot(k):
        return conn.execute("SELECT COALESCE(SUM(amount),0) FROM biz_cash WHERE kind=?", (k,)).fetchone()[0]
    modal_in, w_profit, w_modal = tot("modal"), tot("tarik_untung"), tot("tarik_modal")
    modal = modal_in - w_modal
    return {"modalMasuk": modal_in, "modal": modal, "profit": profit, "withdrawn": w_profit, "modalWithdrawn": w_modal,
            "sisaUntung": profit - w_profit, "saldo": modal + profit - w_profit}


def biz_summary(conn, ym):
    d = svc_list(conn, ym, "", True)
    ents = [{"id": r["id"], "time": r["time"], "kind": r["kind"], "label": BIZ_KINDS.get(r["kind"], r["kind"]), "amount": r["amount"], "note": r["note"] or "", "by": r["by_user"] or ""}
            for r in conn.execute("SELECT * FROM biz_cash ORDER BY time DESC, id DESC LIMIT 300")]
    return {"month": {"ym": ym, "label": d["label"], "count": d["count"], "total": d["total"], "sell": d["sell"], "cost": d["cost"], "profit": d["profit"], "byKind": d["byKind"]},
            "all": biz_totals(conn), "entries": ents}


def svc_lookup(conn, target):
    t = norm_target(target)
    if len(t) < 4:
        return {"found": False}
    r = conn.execute("SELECT l.*, c.name AS cname FROM svc_log l LEFT JOIN customers c ON c.id=l.customer_id WHERE l.target=? ORDER BY l.time DESC, l.id DESC LIMIT 1", (t,)).fetchone()
    if not r:
        c = conn.execute("SELECT id,name FROM customers WHERE phone=? ORDER BY id LIMIT 1", (t,)).fetchone()
        if not c:
            return {"found": False}
        return {"found": True, "customerId": c["id"], "customer": c["name"], "count": 0}
    n = conn.execute("SELECT COUNT(*) FROM svc_log WHERE target=?", (t,)).fetchone()[0]
    return {"found": True, "customerId": r["customer_id"], "customer": r["cname"] or "", "kind": r["kind"], "provider": r["provider"] or "",
            "amount": r["amount"], "sell": r["sell"] if r["sell"] is not None else r["amount"], "time": r["time"], "count": n}


def customers_list(conn, q=""):
    rows = conn.execute("""SELECT c.*, COUNT(l.id) AS n, COALESCE(SUM(l.amount),0) AS total, MAX(l.time) AS last
                            FROM customers c LEFT JOIN svc_log l ON l.customer_id=c.id GROUP BY c.id ORDER BY last DESC, c.name""").fetchall()
    out = []
    ql = (q or "").strip().lower()
    for r in rows:
        tg = [x["target"] for x in conn.execute("SELECT target, COUNT(*) AS n FROM svc_log WHERE customer_id=? GROUP BY target ORDER BY n DESC, MAX(time) DESC LIMIT 5", (r["id"],))]
        if r["phone"] and r["phone"] not in tg:
            tg.insert(0, r["phone"])
        if ql and ql not in r["name"].lower() and not any(ql in t for t in tg) and ql not in (r["note"] or "").lower():
            continue
        out.append({"id": r["id"], "name": r["name"], "phone": r["phone"] or "", "note": r["note"] or "", "count": r["n"], "total": r["total"], "last": r["last"], "targets": tg})
    return out


# ---------- Keuangan: biaya, aset, arus kas, tutup buku ----------
BIAYA_CATS = ["Listrik", "Sewa", "Gaji", "Internet & pulsa", "Plastik & kemasan", "Transportasi", "Perawatan & perbaikan", "Lainnya"]
CASH_KINDS = ("biaya", "prive", "modal")
BULAN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
LAYANAN_RE = re.compile(r"^(Top Up|Pulsa|Token Listrik|Transfer|Tarik Tunai)\b", re.I)


def rupiah(n):
    return ("-" if n < 0 else "") + "Rp " + format(abs(int(n)), ",").replace(",", ".")


def ym_parse(s):
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(s or ""))
    if not m or not (2000 <= int(m.group(1)) <= 2100) or not (1 <= int(m.group(2)) <= 12):
        raise ApiError(400, "Bulan tidak valid")
    return int(m.group(1)), int(m.group(2)) - 1


def month_bounds(y, m0):
    ny, nm = (y + 1, 0) if m0 == 11 else (y, m0 + 1)
    return int(time.mktime((y, m0 + 1, 1, 0, 0, 0, 0, 0, -1)) * 1000), int(time.mktime((ny, nm + 1, 1, 0, 0, 0, 0, 0, -1)) * 1000)


def ym_of_ts(ts):
    t = time.localtime(ts / 1000)
    return "%04d-%02d" % (t.tm_year, t.tm_mon)


def ym_label(ym):
    y, m0 = ym_parse(ym)
    return "%s %d" % (BULAN_ID[m0], y)


def date_to_ts(s):
    """'YYYY-MM-DD' -> ms (pukul 12 siang waktu setempat); kosong = sekarang."""
    if not s:
        return int(time.time() * 1000)
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(s))
    if not m:
        raise ApiError(400, "Tanggal tidak valid")
    try:
        return int(time.mktime((int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, 0, 0, 0, 0, -1)) * 1000)
    except (ValueError, OverflowError):
        raise ApiError(400, "Tanggal tidak valid")


def ensure_month_open(conn, ts):
    ym = ym_of_ts(ts)
    if conn.execute("SELECT 1 FROM month_close WHERE ym=?", (ym,)).fetchone():
        raise ApiError(409, "Bulan %s sudah ditutup buku. Buka kembali dulu di Laporan > Keuangan bila ingin mengubahnya." % ym_label(ym))


def asset_month_index(ts):
    t = time.localtime(ts / 1000)
    return t.tm_year * 12 + (t.tm_mon - 1)


def asset_depr(a, idx):
    """Penyusutan garis lurus per bulan, mulai bulan pembelian; bulan terakhir menyerap sisa pembulatan."""
    b, life, cost = asset_month_index(a["buy_ts"]), max(1, a["life_months"]), a["cost"]
    if idx < b or idx >= b + life:
        return 0
    per = cost // life
    return cost - per * (life - 1) if idx == b + life - 1 else per


def asset_book(a, idx):
    """Nilai buku di akhir bulan idx."""
    b = asset_month_index(a["buy_ts"])
    if idx < b:
        return a["cost"]
    return a["cost"] - sum(asset_depr(a, i) for i in range(b, min(idx, b + max(1, a["life_months"]) - 1) + 1))


def asset_row(a, idx):
    return {"id": a["id"], "name": a["name"], "cost": a["cost"], "buyTs": a["buy_ts"], "lifeMonths": a["life_months"], "note": a["note"] or "",
            "by": a["by_user"] or "", "voidAt": a["void_at"], "monthly": asset_depr(a, idx), "book": asset_book(a, idx)}


def month_finance(conn, ym):
    y, m0 = ym_parse(ym)
    since, until = month_bounds(y, m0)
    idx = y * 12 + m0
    rev_total = conn.execute("SELECT COUNT(*) c, COALESCE(SUM(total),0) t FROM sales WHERE time>=? AND time<? AND void_at IS NULL", (since, until)).fetchone()
    days = conn.execute("SELECT COUNT(DISTINCT date(time/1000,'unixepoch','localtime')) FROM sales WHERE time>=? AND time<? AND void_at IS NULL", (since, until)).fetchone()[0]
    rev_known = cogs = layanan = nocost_rev = 0
    for it in conn.execute("SELECT si.name,si.price,si.cost,si.qty FROM sale_items si JOIN sales s ON s.id=si.sale_id WHERE s.time>=? AND s.time<? AND s.void_at IS NULL", (since, until)):
        if it["cost"] > 0:
            rev_known += it["price"] * it["qty"]
            cogs += it["cost"] * it["qty"]
            if LAYANAN_RE.match(it["name"] or ""):
                layanan += it["cost"] * it["qty"]
        else:
            nocost_rev += it["price"] * it["qty"]
    gross = rev_known - cogs
    stock_buy = conn.execute("SELECT COALESCE(SUM(total),0) FROM purchases WHERE ts>=? AND ts<?", (since, until)).fetchone()[0]
    dmg = damage_totals(conn, since, until)["loss"]
    cash = {k: 0 for k in CASH_KINDS}
    opex_by = {}
    for r in conn.execute("SELECT kind,category,SUM(amount) a FROM cash_entries WHERE ts>=? AND ts<? AND void_at IS NULL GROUP BY kind,category", (since, until)):
        cash[r["kind"]] += r["a"]
        if r["kind"] == "biaya":
            opex_by[r["category"]] = r["a"]
    loan_out = conn.execute("SELECT COALESCE(SUM(amount),0) FROM loans WHERE kind='pinjam' AND ts>=? AND ts<? AND void_at IS NULL", (since, until)).fetchone()[0]
    loan_in = conn.execute("SELECT COALESCE(SUM(amount),0) FROM loans WHERE kind='bayar' AND ts>=? AND ts<? AND void_at IS NULL", (since, until)).fetchone()[0]
    assets_all = conn.execute("SELECT * FROM assets WHERE void_at IS NULL ORDER BY buy_ts, id").fetchall()
    assets_buy = sum(a["cost"] for a in assets_all if since <= a["buy_ts"] < until)
    depr = sum(asset_depr(a, idx) for a in assets_all)
    asset_list = [asset_row(a, idx) for a in assets_all if asset_depr(a, idx) or since <= a["buy_ts"] < until]
    net = gross - dmg - cash["biaya"] - depr
    cin = {"sales": rev_total["t"], "modal": cash["modal"], "loanBack": loan_in}
    cin["total"] = sum(cin.values())
    cout = {"stock": stock_buy, "layanan": layanan, "opex": cash["biaya"], "assets": assets_buy, "prive": cash["prive"], "loanOut": loan_out}
    cout["total"] = sum(cout.values())
    cash_net = cin["total"] - cout["total"]
    py, pm = (y - 1, 11) if m0 == 0 else (y, m0 - 1)
    ps, pu = month_bounds(py, pm)
    prev_omzet = conn.execute("SELECT COALESCE(SUM(total),0) FROM sales WHERE time>=? AND time<? AND void_at IS NULL", (ps, pu)).fetchone()[0]
    qris_m = conn.execute("SELECT COALESCE(SUM(total),0) FROM sales WHERE time>=? AND time<? AND void_at IS NULL AND method='qris'", (since, until)).fetchone()[0]
    f = {"ym": ym, "label": ym_label(ym), "sales": {"count": rev_total["c"], "omzet": rev_total["t"], "qris": qris_m, "days": days, "cogs": cogs, "noCostOmzet": nocost_rev, "prevOmzet": prev_omzet},
         "pl": {"gross": gross, "damage": dmg, "opex": cash["biaya"], "opexBy": opex_by, "depr": depr, "net": net},
         "cash": {"in": cin, "out": cout, "net": cash_net}, "assets": asset_list, "assetBuy": assets_buy,
         "stockTied": stock_buy - cogs}
    f["status"] = finance_status(f)
    c = conn.execute("SELECT * FROM month_close WHERE ym=?", (ym,)).fetchone()
    if c:
        snap = json.loads(c["snapshot"])
        f["closed"] = {"at": c["closed_at"], "by": c["closed_by"] or "", "snapshot": snap,
                       "changed": snap.get("net") != net or snap.get("cashNet") != cash_net}
    else:
        f["closed"] = None
    return f


def finance_status(f):
    pl, ca, sa = f["pl"], f["cash"], f["sales"]
    active = sa["count"] or ca["out"]["total"] or ca["in"]["total"] or f["assets"] or pl["opex"]
    if not active:
        return {"profit": "kosong", "flow": "kosong", "headline": "Belum ada aktivitas keuangan di bulan %s." % f["label"], "text": []}
    net = pl["net"]
    profit = "untung" if net > 0 else ("rugi" if net < 0 else "impas")
    if not sa["omzet"]:
        flow = "berhenti"
    elif ca["net"] >= 0:
        flow = "lancar"
    elif net > 0:
        flow = "terserap"
    else:
        flow = "perhatian"
    word = {"untung": "UNTUNG", "rugi": "RUGI", "impas": "IMPAS (tidak untung, tidak rugi)"}[profit]
    head = "Bulan %s: toko %s%s." % (f["label"], word, "" if profit == "impas" else " " + rupiah(abs(net)))
    t = []
    parts = ["laba kotor penjualan %s" % rupiah(pl["gross"])]
    if pl["opex"]:
        parts.append("dikurangi biaya operasional %s" % rupiah(pl["opex"]))
    if pl["depr"]:
        parts.append("penyusutan aset %s" % rupiah(pl["depr"]))
    if pl["damage"]:
        parts.append("rugi barang rusak %s" % rupiah(pl["damage"]))
    t.append("Rinciannya: " + ", ".join(parts) + ".")
    t.append("Uang masuk %s, uang keluar %s, jadi kas bersih %s %s." % (rupiah(ca["in"]["total"]), rupiah(ca["out"]["total"]), "naik" if ca["net"] >= 0 else "turun", rupiah(abs(ca["net"]))))
    co = ca["out"]
    if flow == "berhenti":
        t.append("Perputaran uang: TIDAK BERJALAN. Tidak ada penjualan bulan ini, sedangkan uang tetap keluar.")
    elif flow == "lancar":
        t.append("Perputaran uang: BERJALAN LANCAR. Uang yang masuk dari penjualan lebih besar dari uang yang keluar.")
    else:
        big = sorted([("belanja stok", co["stock"]), ("pembelian aset", co["assets"]), ("prive (diambil pemilik)", co["prive"]), ("pinjaman kas", co["loanOut"]), ("biaya operasional", co["opex"])], key=lambda x: -x[1])
        why = ", ".join("%s %s" % (n, rupiah(v)) for n, v in big[:2] if v)
        if flow == "terserap":
            t.append("Perputaran uang: BERJALAN, tetapi kas turun walau toko untung. Uang terserap terutama oleh %s." % (why or "pengeluaran lain"))
        else:
            t.append("Perputaran uang: PERLU PERHATIAN. Toko rugi dan kas turun. Pengeluaran terbesar: %s." % (why or "biaya"))
    if f["assetBuy"]:
        t.append("Pembelian aset %s dicatat sebagai aset, bukan biaya habis: tidak langsung memotong laba, hanya penyusutannya per bulan." % rupiah(f["assetBuy"]))
    if f["stockTied"] > 0 and co["stock"]:
        t.append("Belanja stok %s lebih besar dari modal barang terjual %s, sehingga %s tertahan sebagai persediaan di rak." % (rupiah(co["stock"]), rupiah(sa["cogs"]), rupiah(f["stockTied"])))
    if sa["prevOmzet"] and sa["omzet"]:
        ch = round((sa["omzet"] - sa["prevOmzet"]) / sa["prevOmzet"] * 100)
        t.append("Omzet %s dibanding bulan lalu (%s)." % (("naik %d%%" % ch) if ch > 0 else (("turun %d%%" % -ch) if ch < 0 else "sama"), rupiah(sa["prevOmzet"])))
    if sa["noCostOmzet"]:
        t.append("Perhatian: omzet %s belum punya harga modal sehingga untungnya belum dihitung. Laba sebenarnya bisa lebih tinggi." % rupiah(sa["noCostOmzet"]))
    if sa["count"] and not co["stock"]:
        t.append("Perhatian: tidak ada catatan Barang masuk bulan ini. Bila toko membeli stok, catat lewat tombol Barang masuk agar arus kas akurat.")
    return {"profit": profit, "flow": flow, "headline": head, "text": t}


def cash_row(r):
    return {"id": r["id"], "ts": r["ts"], "kind": r["kind"], "category": r["category"] or "", "amount": r["amount"], "note": r["note"] or "",
            "by": r["by_user"] or "", "voidAt": r["void_at"], "voidBy": r["void_by"] or ""}



def dump(conn):
    s = get_settings(conn)
    prods = all_products(conn)
    return {
        "app": "kasir-toko",
        "version": 2,
        "exportedAt": int(time.time() * 1000),
        "products": prods,
        "transactions": load_sales(conn, None, None, include_void=True),
        "users": [{"name": r["name"], "role": r["role"], "salt": r["salt"], "pinHash": r["pin_hash"], "active": bool(r["active"]), "weak": bool(r["weak"])}
                  for r in conn.execute("SELECT * FROM users ORDER BY id")],
        "settings": {"storeName": s["storeName"], "lowStock": int(s["lowStock"]), "kasirPriceEdit": s.get("kasirPriceEdit") == "1",
                     "storeInfo": s.get("storeInfo", ""), "receiptFooter": s.get("receiptFooter", ""),
                     "fees": public_settings(s)["fees"], "promos": get_promos_raw(s)},
        "nextId": (max([p["id"] for p in prods]) + 1) if prods else 1,
        "txCounter": last_sale_no(conn),
        "loans": [{"ts": r["ts"], "person": r["person"], "kind": r["kind"], "amount": r["amount"], "note": r["note"] or "",
                   "by": r["by_user"] or "", "voidAt": r["void_at"], "voidBy": r["void_by"] or ""}
                  for r in conn.execute("SELECT * FROM loans ORDER BY id")],
        "customers": [{"id": r["id"], "name": r["name"], "phone": r["phone"] or "", "note": r["note"] or "", "created": r["created"]} for r in conn.execute("SELECT * FROM customers ORDER BY id")],
        "svcLog": [{"id": r["id"], "time": r["time"], "kind": r["kind"], "target": r["target"], "amount": r["amount"], "provider": r["provider"] or "", "note": r["note"] or "",
                    "customerId": r["customer_id"], "by": r["by_user"] or "", "sell": r["sell"], "cost": r["cost"]} for r in conn.execute("SELECT * FROM svc_log ORDER BY id")],
        "bizCash": [{"id": r["id"], "time": r["time"], "kind": r["kind"], "amount": r["amount"], "note": r["note"] or "", "by": r["by_user"] or ""} for r in conn.execute("SELECT * FROM biz_cash ORDER BY id")],
        "drawer": {str(k): v for k, v in drawer_counts(conn).items()},
        "cashEntries": [cash_row(r) for r in conn.execute("SELECT * FROM cash_entries ORDER BY id")],
        "assets": [{"name": r["name"], "cost": r["cost"], "buyTs": r["buy_ts"], "lifeMonths": r["life_months"], "note": r["note"] or "", "by": r["by_user"] or "",
                    "voidAt": r["void_at"], "voidBy": r["void_by"] or ""} for r in conn.execute("SELECT * FROM assets ORDER BY id")],
        "monthClose": [{"ym": r["ym"], "closedAt": r["closed_at"], "by": r["closed_by"] or "", "snapshot": json.loads(r["snapshot"])} for r in conn.execute("SELECT * FROM month_close")],
        "damages": [{"ts": r["ts"], "name": r["name"], "unit": r["unit"] or "", "qty": r["qty"], "cost": r["cost"], "reason": r["reason"], "note": r["note"] or "",
                     "by": r["by_user"] or "", "voidAt": r["void_at"], "voidBy": r["void_by"] or ""} for r in conn.execute("SELECT * FROM damages ORDER BY id")],
        "purchases": [{"ts": p["ts"], "supplier": p["supplier"], "total": p["total"], "by": p["by"],
                       "items": [{"name": i["name"], "qty": i["qty"], "total": i["total"], "cost": i["cost"], "price": i["price"], "isNew": i["isNew"], "unit": i["unit"], "factor": i["factor"]} for i in p["items"]]}
                      for p in purchase_list(conn, 5000)],
    }


def restore_id(row, used):
    """Pertahankan nomor id asli dari cadangan (kalau ada dan belum dipakai); selain itu None = nomor baru otomatis."""
    try:
        i = int(row.get("id"))
    except Exception:
        return None
    if i < 1 or i in used:
        return None
    used.add(i)
    return i


def restore(conn, d):
    if not isinstance(d, dict) or not isinstance(d.get("products"), list):
        raise ApiError(400, "File cadangan tidak valid")
    if len(d["products"]) > 50000:
        raise ApiError(400, "Data terlalu besar")
    products, seen_ids, seen_names, seen_barcodes = [], set(), set(), set()
    for p in d["products"]:
        if not isinstance(p, dict):
            raise ApiError(400, "File cadangan tidak valid")
        c = clean_product({"name": p.get("name"), "cat": p.get("cat"), "unit": p.get("unit"), "cost": p.get("cost", 0), "price": p.get("price"), "stock": p.get("stock", 0), "barcode": p.get("barcode")})
        if c["name"].lower() in seen_names:
            continue
        seen_names.add(c["name"].lower())
        if c["barcode"]:
            if c["barcode"] in seen_barcodes:
                c["barcode"] = None  # barcode duplikat di file cadangan, jangan sampai melanggar unique index
            else:
                seen_barcodes.add(c["barcode"])
        try:
            pid = int(p.get("id"))
        except Exception:
            pid = None
        if pid is None or pid in seen_ids or pid <= 0:
            pid = None
        c["id"] = pid
        c["units"] = p.get("units")
        if pid:
            seen_ids.add(pid)
        products.append(c)
    nxt = (max(seen_ids) if seen_ids else 0) + 1
    for c in products:
        if not c["id"]:
            c["id"] = nxt
            nxt += 1
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM sale_items")
        conn.execute("DELETE FROM sales")
        conn.execute("DELETE FROM product_photos")
        conn.execute("DELETE FROM product_units")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('products','sales','sale_items')")
        for c in products:
            conn.execute(
                "INSERT INTO products(id,name,cat,unit,cost,price,stock,barcode) VALUES(?,?,?,?,?,?,?,?)",
                (c["id"], c["name"], c["cat"], c["unit"], c["cost"], c["price"], c["stock"], c["barcode"]),
            )
            try:
                save_units(conn, c["id"], clean_units(c.get("units"), c["unit"]))
            except ApiError:
                pass
        used = set()
        for t in d.get("transactions") or []:
            try:
                no = int(t.get("no"))
                if no in used or no <= 0:
                    no = None
                total, paid, tm = int(t["total"]), int(t["paid"]), int(t["time"])
                items = t.get("items") or []
            except Exception:
                continue
            try:
                void_at = int(t["voidAt"]) if t.get("voidAt") else None
            except Exception:
                void_at = None
            void_reason = clean_text(t.get("voidReason"), "Alasan", 200) if void_at else None
            cashier = clean_text(t.get("cashier"), "Kasir", 30) or None
            void_by = (clean_text(t.get("voidBy"), "Pembatal", 30) or None) if void_at else None
            cur = conn.execute(
                "INSERT INTO sales(id,time,total,paid,change_amt,void_at,void_reason,cashier,void_by,method,pay_ref,cash_adj) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (no, tm, total, paid, paid - total, void_at, void_reason, cashier, void_by, "qris" if t.get("method") == "qris" else "tunai",
                 (re.sub(r"[^0-9A-Za-z]", "", str(t.get("payRef") or ""))[:8] or None) if t.get("method") == "qris" else None,
                 to_int(t["cashAdj"], "cashAdj", -100_000_000) if t.get("cashAdj") is not None else None),
            )
            sid = cur.lastrowid
            used.add(sid)
            for it in items:
                try:
                    conn.execute(
                        "INSERT INTO sale_items(sale_id,product_id,name,unit,price,cost,qty,factor) VALUES(?,?,?,?,?,?,?,?)",
                        (sid, it.get("id"), str(it["name"])[:200], str(it.get("unit") or "pcs"), int(it["price"]), int(it.get("cost") or 0), int(it["qty"]), max(1, int(it.get("factor") or 1))),
                    )
                except Exception:
                    continue
        if isinstance(d.get("customers"), list):
            conn.execute("DELETE FROM svc_log"); conn.execute("DELETE FROM customers")
            for c in d["customers"][:50000]:
                try:
                    conn.execute("INSERT INTO customers(id,name,phone,note,created) VALUES(?,?,?,?,?)", (int(c["id"]), clean_text(c["name"], "Nama", 60, required=True),
                                 norm_target(c.get("phone")), clean_text(c.get("note"), "Catatan", 200), int(c.get("created") or time.time() * 1000)))
                except Exception:
                    continue
            svc_used = set()
            for l in (d.get("svcLog") or [])[:200000]:
                try:
                    if l["kind"] not in SVC_KINDS: continue
                    sid_ = restore_id(l, svc_used)
                    conn.execute("INSERT INTO svc_log(id,time,kind,target,amount,provider,note,customer_id,by_user,sell,cost) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                 (sid_, int(l["time"]), l["kind"], norm_target(l["target"]), int(l.get("amount") or 0), clean_text(l.get("provider"), "Operator", 30),
                                  clean_text(l.get("note"), "Keterangan", 120), l.get("customerId"), clean_text(l.get("by"), "Oleh", 60),
                                  int(l["sell"]) if l.get("sell") is not None else None, int(l["cost"]) if l.get("cost") is not None else None))
                except Exception:
                    continue
        if isinstance(d.get("bizCash"), list):
            conn.execute("DELETE FROM biz_cash")
            biz_used = set()
            for l in d["bizCash"][:20000]:
                try:
                    if l["kind"] not in BIZ_KINDS: continue
                    conn.execute("INSERT INTO biz_cash(id,time,kind,amount,note,by_user) VALUES(?,?,?,?,?,?)", (restore_id(l, biz_used), int(l["time"]), l["kind"], int(l["amount"]),
                                 clean_text(l.get("note"), "Catatan", 120), clean_text(l.get("by"), "Oleh", 60)))
                except Exception:
                    continue
        if isinstance(d.get("loans"), list):
            conn.execute("DELETE FROM loans")
            for l in d["loans"][:20000]:
                try:
                    kind = l["kind"]
                    if kind not in ("pinjam", "bayar"): continue
                    conn.execute("INSERT INTO loans(ts,person,kind,amount,note,by_user,void_at,void_by) VALUES(?,?,?,?,?,?,?,?)",
                                 (int(l["ts"]), clean_text(l["person"], "Nama", 60, required=True), kind, int(l["amount"]),
                                  clean_text(l.get("note"), "Catatan", 200), clean_text(l.get("by"), "Oleh", 60),
                                  int(l["voidAt"]) if l.get("voidAt") else None, clean_text(l.get("voidBy"), "Oleh", 60) or None))
                except Exception:
                    continue
        dc = clean_notes(d.get("drawer"))
        if dc is not None:
            for dn in DENOMS:
                conn.execute("INSERT INTO drawer(denom,cnt) VALUES(?,?) ON CONFLICT(denom) DO UPDATE SET cnt=excluded.cnt", (dn, dc.get(dn, 0)))
        if isinstance(d.get("cashEntries"), list):
            conn.execute("DELETE FROM cash_entries")
            for x in d["cashEntries"][:50000]:
                try:
                    if x.get("kind") not in CASH_KINDS: continue
                    conn.execute("INSERT INTO cash_entries(ts,kind,category,amount,note,by_user,void_at,void_by) VALUES(?,?,?,?,?,?,?,?)",
                                 (int(x["ts"]), x["kind"], clean_text(x.get("category"), "Kategori", 40), int(x["amount"]), clean_text(x.get("note"), "Catatan", 200),
                                  clean_text(x.get("by"), "Oleh", 60), int(x["voidAt"]) if x.get("voidAt") else None, clean_text(x.get("voidBy"), "Oleh", 60) or None))
                except Exception:
                    continue
        if isinstance(d.get("assets"), list):
            conn.execute("DELETE FROM assets")
            for x in d["assets"][:5000]:
                try:
                    conn.execute("INSERT INTO assets(name,cost,buy_ts,life_months,note,by_user,void_at,void_by) VALUES(?,?,?,?,?,?,?,?)",
                                 (clean_text(x["name"], "Nama aset", 100, required=True), int(x["cost"]), int(x["buyTs"]), max(1, int(x.get("lifeMonths") or 36)), clean_text(x.get("note"), "Catatan", 200),
                                  clean_text(x.get("by"), "Oleh", 60), int(x["voidAt"]) if x.get("voidAt") else None, clean_text(x.get("voidBy"), "Oleh", 60) or None))
                except Exception:
                    continue
        if isinstance(d.get("monthClose"), list):
            conn.execute("DELETE FROM month_close")
            for x in d["monthClose"][:600]:
                try:
                    ym_parse(x["ym"])
                    conn.execute("INSERT INTO month_close(ym,closed_at,closed_by,snapshot) VALUES(?,?,?,?)", (x["ym"], int(x["closedAt"]), clean_text(x.get("by"), "Oleh", 60), json.dumps(x["snapshot"])))
                except Exception:
                    continue
        if isinstance(d.get("damages"), list):
            conn.execute("DELETE FROM damages")
            for x in d["damages"][:20000]:
                try:
                    if x.get("reason") not in DAMAGE_REASONS: continue
                    conn.execute("INSERT INTO damages(ts,product_id,name,unit,qty,cost,reason,note,by_user,void_at,void_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                 (int(x["ts"]), None, clean_text(x["name"], "Nama", 200, required=True), clean_text(x.get("unit"), "Satuan", 20), int(x["qty"]), int(x.get("cost") or 0),
                                  x["reason"], clean_text(x.get("note"), "Catatan", 200), clean_text(x.get("by"), "Oleh", 60),
                                  int(x["voidAt"]) if x.get("voidAt") else None, clean_text(x.get("voidBy"), "Oleh", 60) or None))
                except Exception:
                    continue
        if isinstance(d.get("purchases"), list):
            conn.execute("DELETE FROM purchase_items")
            conn.execute("DELETE FROM purchases")
            for p in reversed(d["purchases"][:5000]):
                try:
                    cur = conn.execute("INSERT INTO purchases(ts,supplier,total,by_user) VALUES(?,?,?,?)",
                                       (int(p["ts"]), clean_text(p["supplier"], "Supplier", 80, required=True), int(p["total"]), clean_text(p.get("by"), "Oleh", 60)))
                    for i in (p.get("items") or [])[:700]:
                        conn.execute("INSERT INTO purchase_items(purchase_id,product_id,name,qty,total,cost,price,is_new,unit,factor) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                     (cur.lastrowid, None, clean_text(i["name"], "Nama", 200, required=True), int(i["qty"]), int(i["total"]), int(i["cost"]), int(i["price"]), 1 if i.get("isNew") else 0,
                                      clean_text(i.get("unit"), "Satuan", 20) or None, max(1, int(i.get("factor") or 1))))
                except Exception:
                    continue
        st = d.get("settings") or {}
        if isinstance(st, dict):
            if "storeName" in st:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('storeName',?)", (clean_text(st["storeName"], "Nama toko", 80, default="Toko"),))
            if "kasirPriceEdit" in st:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('kasirPriceEdit',?)", ("1" if st["kasirPriceEdit"] else "0",))
            if "lowStock" in st:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('lowStock',?)", (str(to_int(st["lowStock"], "Batas stok")),))
            if "storeInfo" in st:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('storeInfo',?)", (clean_multiline(st["storeInfo"], 200),))
            if "receiptFooter" in st:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('receiptFooter',?)", (clean_text(st["receiptFooter"], "Catatan struk", 100),))
            if "promos" in st:
                try:
                    set_setting(conn, "promos", json.dumps(clean_promos(conn, st["promos"])))
                except Exception:
                    pass
            if isinstance(st.get("fees"), dict):
                for fk, sk in (("ewallet", "feeEwallet"), ("pulsa", "feePulsa"), ("pulsaHigh", "feePulsaHigh"), ("token", "feeToken"), ("transfer", "feeTransfer"), ("tarik", "feeTarik")):
                    if fk in st["fees"]:
                        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (sk, str(to_int(st["fees"][fk], "Biaya admin"))))
        relogin = False
        us = d.get("users")
        if isinstance(us, list):
            clean = []
            for u in us:
                try:
                    nm = clean_text(u.get("name"), "Nama", 30, required=True)
                    bytes.fromhex(u["salt"])
                    ph = str(u["pinHash"])
                    if u.get("role") not in ROLES or len(ph) != 64:
                        raise ValueError
                    int(ph, 16)
                    clean.append((nm, u["role"], u["salt"], ph, 1 if u.get("active", True) else 0, 1 if u.get("weak") else 0))
                except Exception:
                    continue
            names = set()
            clean = [c for c in clean if not (c[0].lower() in names or names.add(c[0].lower()))]
            if any(c[1] == "owner" and c[4] for c in clean):
                conn.execute("DELETE FROM sessions")
                conn.execute("DELETE FROM users")
                conn.execute("DELETE FROM sqlite_sequence WHERE name='users'")
                for c in clean:
                    conn.execute("INSERT INTO users(name,role,salt,pin_hash,active,weak,created) VALUES(?,?,?,?,?,?,?)", c + (int(time.time() * 1000),))
                relogin = True
        conn.execute("COMMIT")
        return relogin
    except Exception:
        conn.execute("ROLLBACK")
        raise


MAX_DB_UPLOAD = 400 * 1024 * 1024


def export_db_bytes(conn):
    """Salinan utuh database (barang, foto, transaksi, akun, keuangan, logo, lisensi) untuk pindah perangkat."""
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=DATA_DIR)
    os.close(fd)
    try:
        dst = sqlite3.connect(tmp)
        try:
            conn.backup(dst)
        finally:
            dst.close()
        with open(tmp, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def restore_db_file(conn, path):
    """Ganti seluruh isi database dengan berkas database dari perangkat lain (sudah divalidasi dulu)."""
    try:
        src = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(path.replace("\\", "/")), uri=True)
    except sqlite3.Error:
        raise ApiError(400, "Berkas ini bukan database Kasir Toko.")
    try:
        try:
            tabs = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            need = {"products", "users", "sales", "settings"}
            if not need <= tabs:
                raise ApiError(400, "Berkas ini bukan database Kasir Toko (tabel tidak lengkap).")
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ApiError(400, "Berkas database rusak (gagal pemeriksaan integritas).")
            if not src.execute("SELECT 1 FROM users WHERE role='owner' AND active=1 LIMIT 1").fetchone():
                raise ApiError(400, "Database ini tidak punya akun pemilik.")
        except sqlite3.Error:
            raise ApiError(400, "Berkas ini bukan database Kasir Toko.")
        # salinan pengaman isi saat ini, supaya bisa dikembalikan bila perlu
        os.makedirs(BACKUP_DIR, exist_ok=True)
        safe = os.path.join(BACKUP_DIR, "sebelum-pindah-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
        sd = sqlite3.connect(safe)
        try:
            conn.backup(sd)
        finally:
            sd.close()
        try:
            log_lama = akt.semua_baris(conn) if akt else []
        except Exception:
            log_lama = []
        src.backup(conn)
    finally:
        src.close()
    init_db()   # lengkapi tabel/kolom baru bila berkas berasal dari versi lebih lama
    c2 = db()
    try:
        if akt and log_lama:
            akt.gabung_setelah_pulih(c2, log_lama)   # riwayat aktivitas tidak ikut "mundur" saat database dipulihkan
        c2.execute("DELETE FROM sessions")
        c2.execute("DELETE FROM settings WHERE key IN ('backupDir','backupLastErr','backupLastOk')")
    finally:
        c2.close()


def reset_all(conn):
    os.makedirs(BACKUP_DIR, exist_ok=True)   # salinan pengaman: bisa dikembalikan lewat Pulihkan database
    safe = os.path.join(BACKUP_DIR, "sebelum-reset-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
    sd = sqlite3.connect(safe)
    try:
        conn.backup(sd)
    finally:
        sd.close()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for t in ("held", "damages", "purchase_items", "purchases", "shifts"):   # data yang menunjuk barang/penjualan yang dihapus
            conn.execute("DELETE FROM %s" % t)
        conn.execute("DELETE FROM sale_items")
        conn.execute("DELETE FROM sales")
        conn.execute("DELETE FROM product_photos")
        conn.execute("DELETE FROM product_units")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('products','sales','sale_items')")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    seed_products(conn)


# ---------------------------------------------------------------- HTTP
def hide_cost(x):
    """Harga modal barang tidak boleh sampai ke kasir/mitra, di respons apa pun (termasuk daftar barang di pesan error)."""
    if isinstance(x, list):
        return [hide_cost(i) for i in x]
    if isinstance(x, dict):
        out = {k: hide_cost(v) for k, v in x.items()}
        if "cost" in out and "price" in out and ("stock" in out or "qty" in out):
            out["cost"] = 0
        return out
    return x


_NO = object()   # penanda: bagian _api_* ini tidak menangani permintaan, lanjut ke bagian berikutnya


class Handler(BaseHTTPRequestHandler):
    server_version = "KasirToko/1.0"
    protocol_version = "HTTP/1.1"
    timeout = 30   # koneksi diam/menggantung ditutup otomatis (mencegah satu perangkat menahan server)

    def log_message(self, *args):
        pass

    def _drain_body(self):
        """Buang isi permintaan yang belum dibaca (mis. POST {} pada rute yang tak memakai isi)
        supaya tidak terbaca sebagai permintaan berikutnya pada koneksi yang sama."""
        if getattr(self, "_body_read", False):
            return
        self._body_read = True
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if 0 < n <= 30 * 1024 * 1024:
            try:
                self.rfile.read(n)
            except OSError:
                pass

    def _send(self, code, payload=None, raw=None, ctype="application/json; charset=utf-8"):
        self._drain_body()
        self._resp = payload if raw is None else None
        if raw is None and getattr(self, "_role", None) not in (None, "owner"):
            payload = hide_cost(payload)
        body = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self):
        if getattr(self, "_body_cache", None) is not None:
            return self._body_cache
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > 30 * 1024 * 1024:
            raise ApiError(413, "Data terlalu besar")
        self._body_read = True
        raw = self.rfile.read(n) if n else b""
        if not raw:
            self._body_cache = {}
            return {}
        try:
            self._body_cache = json.loads(raw.decode("utf-8"))
            return self._body_cache
        except Exception:
            raise ApiError(400, "Format data tidak valid")

    def _check_origin(self):
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host", ""):
            raise ApiError(403, "Asal permintaan tidak diizinkan")

    def _ip(self):
        return self.client_address[0] if self.client_address else "?"

    def _user(self, conn):
        """Pengguna yang sedang masuk (dari header X-Session); 401 bila belum masuk."""
        u = session_user(conn, self.headers.get("X-Session", ""))
        if not u:
            raise ApiError(401, "Silakan masuk dulu.", login=True)
        self._role = u["role"]
        self._actor = {"id": u["id"], "name": u["name"], "role": u["role"]}
        return u

    def _store(self, conn):
        """Pengguna toko (pemilik atau kasir). Akun mitra hanya untuk Buku pulsa & token."""
        u = self._user(conn)
        if u["role"] == "mitra":
            raise ApiError(403, "Akun mitra hanya untuk Buku pulsa & token.")
        return u

    def _biz(self, conn):
        u = self._user(conn)
        if u["role"] not in ("owner", "mitra"):
            raise ApiError(403, "Hanya pemilik toko atau pemilik usaha pulsa & token yang boleh melihat ini.")
        return u

    def _owner(self, conn):
        u = self._user(conn)
        if u["role"] != "owner":
            raise ApiError(403, "Hanya pemilik toko yang boleh melakukan ini.")
        return u

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        self._body_read = False
        self._body_cache = None
        self._resp = None
        self._actor = None
        self._api_path = ""
        self._role = None   # peran diisi ulang oleh _user() di tiap permintaan (koneksi bisa dipakai berulang)
        try:
            u = urlparse(self.path)
            path, qs = u.path, parse_qs(u.query)
            if LAN["https_only"] and HTTPS_INFO.get("httpsPort") and not isinstance(self.connection, ssl.SSLSocket) \
                    and self.client_address and self.client_address[0] not in ("127.0.0.1", "::1"):
                # Perangkat lain di Wi-Fi memakai http polos: PIN bisa disadap. Arahkan ke https.
                host = (self.headers.get("Host") or "").split(":")[0] or "localhost"
                dest = "https://%s:%d/" % (host, HTTPS_INFO["httpsPort"])
                if path.startswith("/api/"):
                    return self._send(403, {"error": "Buka kasir lewat alamat aman: " + dest})
                self.send_response(302)
                self.send_header("Location", dest)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "GET" and path in ("/", "/index.html"):
                with open(INDEX_PATH, "rb") as f:
                    self._send(200, raw=f.read(), ctype="text/html; charset=utf-8")
            elif method == "GET" and path in VENDOR_FILES:
                fp = os.path.join(BASE, "vendor", VENDOR_FILES[path])
                if not os.path.isfile(fp):
                    self._send(204, raw=b"")
                else:
                    with open(fp, "rb") as f:
                        self._send(200, raw=f.read(), ctype="application/javascript; charset=utf-8")
            elif method == "GET" and path == "/favicon.ico":
                self._send(204, raw=b"")
            elif path.startswith("/api/"):
                if method != "GET":
                    self._check_origin()
                self._api(method, path, qs)
            else:
                self._send(404, {"error": "Tidak ditemukan"})
        except ApiError as e:
            out = {"error": e.msg}
            out.update(e.extra)
            self._audit_fail(method, e)
            try:
                self._send(e.code, out)
            except OSError:
                pass  # koneksi klien sudah putus (HP mati layar/pindah Wi-Fi) - abaikan
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError):
            pass  # koneksi klien terputus mendadak - normal, bukan bug di aplikasi
        except Exception:
            traceback.print_exc()
            try:
                self._send(500, {"error": "Terjadi kesalahan pada server"})
            except OSError:
                pass

    def _audit_fail(self, method, e):
        """Catat percobaan yang ditolak (PIN salah, diblokir sementara, akses tanpa izin)."""
        if not akt or e.code not in (401, 403, 429) or not getattr(self, "_api_path", ""):
            return
        path = self._api_path
        if e.code == 401 and path not in ("/api/auth/login", "/api/auth/approve", "/api/auth/reset-pin", "/api/reset") :
            return   # 401 biasa = sesi habis, bukan percobaan menebak
        try:
            conn = db()
            try:
                who = ""
                if path == "/api/auth/login":
                    try:
                        r = conn.execute("SELECT name FROM users WHERE id=?", (int(self._body_cache.get("userId")),)).fetchone()
                        who = r["name"] if r else "akun tak dikenal"
                    except Exception:
                        who = "akun tak dikenal"
                lab = {"/api/auth/login": "masuk sebagai %s" % akt.B(who), "/api/auth/approve": "persetujuan pemilik",
                       "/api/auth/reset-pin": "mengatur ulang PIN pemilik", "/api/reset": "menghapus semua data",
                       "/api/auth/change-pin": "mengganti PIN"}.get(path, "%s %s" % (method, re.sub(r"/\d+", "/#", path)))
                aktor = self._actor if e.code == 403 else None
                teks = ("Percobaan %s ditolak: %s" % (lab, e.msg))
                akt.catat(conn, aktor, teks, "gagal", "warn", self._ip(), dedup=30)
            finally:
                conn.close()
        except Exception:
            pass

    def _audit_done(self, conn, method, path, before):
        if not akt:
            return
        try:
            akt.sesudah(conn, getattr(self, "_actor", None), method, path, self._body_cache or {}, self._resp, before, self._ip())
        except Exception:
            traceback.print_exc()

    def _api(self, method, path, qs):
        conn = db()
        self._api_path = path
        try:
            before = {}
            if akt and method != "GET":
                try:
                    if not self._actor:
                        su = session_user(conn, self.headers.get("X-Session", ""))
                        if su:
                            self._actor = {"id": su["id"], "name": su["name"], "role": su["role"]}
                except Exception:
                    pass
                before = akt.sebelum(conn, method, path)
            for part in (self._api_ops, self._api_toko, self._api_auth, self._api_kasir, self._api_buku, self._api_pemilik, self._api_data):
                r = part(conn, method, path, qs)
                if r is not _NO:
                    if method != "GET":
                        self._audit_done(conn, method, path, before)
                    return r
            raise ApiError(404, "Tidak ditemukan")
        finally:
            conn.close()

    def _api_ops(self, conn, method, path, qs):
        """Shift, pembelian, keuangan, kas, aset, pinjaman, barang rusak."""
        if method == "GET" and path == "/api/info":
            info = dict(HTTPS_INFO)
            info.update({"app": "kasir-toko", "version": APP_VERSION, "httpPort": RUNTIME.get("port"), "ip": RUNTIME.get("ip")})
            return self._send(200, info)

        if method == "GET" and path == "/api/shift":
            u = self._store(conn)
            return self._send(200, shift_state(conn, u["name"]))

        if method == "POST" and path == "/api/shift/close":
            u = self._store(conn)
            d = self._json_body()
            opening = to_int(d.get("opening", 0), "Modal awal laci")
            counted = to_int(d.get("counted", 0), "Uang di laci")
            st = shift_state(conn, u["name"])
            diff = counted - (opening + st["cashTotal"] - st["loanOut"] + st["loanIn"])   # QRIS tidak masuk laci
            note = clean_text(d.get("note"), "Catatan", 200)
            cur = conn.execute(
                "INSERT INTO shifts(user_name,start_ms,end_ms,sales_count,sales_total,opening,counted,diff,note,loan_out,loan_in,qris_total) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (u["name"], st["start"], st["end"], st["count"], st["total"], opening, counted, diff, note, st["loanOut"], st["loanIn"], st["qrisTotal"]))
            return self._send(201, dict(st, id=cur.lastrowid, opening=opening, counted=counted, diff=diff, note=note, name=u["name"]))

        if method == "GET" and path == "/api/shifts":
            self._owner(conn)
            rows = conn.execute("SELECT * FROM shifts ORDER BY id DESC LIMIT 60").fetchall()
            return self._send(200, {"shifts": [{"id": r["id"], "name": r["user_name"], "start": r["start_ms"], "end": r["end_ms"],
                "count": r["sales_count"], "total": r["sales_total"], "opening": r["opening"], "counted": r["counted"],
                "diff": r["diff"], "note": r["note"] or "", "loanOut": r["loan_out"], "loanIn": r["loan_in"], "qris": r["qris_total"] or 0} for r in rows]})

        if path.startswith("/api/purchase"):
            u = self._owner(conn)
            if nota is None and path != "/api/purchases":
                raise ApiError(501, "Fitur Barang masuk butuh satu pembaruan lagi: jalankan perbarui.py sekali lagi dengan berkas zip yang sama, lalu mulai ulang server.")
            if method == "GET" and path == "/api/purchases":
                return self._send(200, {"purchases": purchase_list(conn)})
            if method == "POST" and path == "/api/purchase":
                return self._send(201, commit_purchase(conn, self._json_body(), u))
            if method == "POST" and path in ("/api/purchase/read-xlsx", "/api/purchase/read-image", "/api/purchase/write-xlsx"):
                d = self._json_body()
                try:
                    if path.endswith("write-xlsx"):
                        sheets = d.get("sheets")
                        if not isinstance(sheets, list) or not sheets or len(sheets) > 30:
                            raise ApiError(400, "Tidak ada nota untuk diekspor.")
                        data = nota.write_xlsx(sheets[:30], margin=max(0.0, min(5.0, float(d.get("margin", 0.1)))))
                        return self._send(200, {"file": base64.b64encode(data).decode("ascii")})
                    b64 = str(d.get("file" if path.endswith("xlsx") else "image") or "")
                    if b64.startswith("data:") and "," in b64[:200]:
                        b64 = b64.split(",", 1)[1]
                    try:
                        raw = base64.b64decode(b64)
                    except Exception:
                        raw = b""
                    if not raw:
                        raise ApiError(400, "Berkas tidak valid.")
                    if path.endswith("read-xlsx"):
                        return self._send(200, {"sheets": nota.read_xlsx(raw)})
                    return self._send(200, nota.read_nota_image(raw))
                except nota.NotaError as e:
                    raise ApiError(400, str(e))
                except ocr_topup.OcrUnavailable as e:
                    raise ApiError(501, str(e))
                except ValueError as e:
                    raise ApiError(400, str(e))

        if method == "GET" and path == "/api/finance":
            self._owner(conn)
            ym = parse_qs(urlparse(self.path).query).get("ym", [""])[0] or ym_of_ts(int(time.time() * 1000))
            f = month_finance(conn, ym)
            y, m0 = ym_parse(ym)
            s, e = month_bounds(y, m0)
            ents = conn.execute("SELECT * FROM cash_entries WHERE ts>=? AND ts<? ORDER BY ts DESC, id DESC LIMIT 500", (s, e)).fetchall()
            f["entries"] = [cash_row(r) for r in ents]
            f["cats"] = BIAYA_CATS
            return self._send(200, f)

        if method == "POST" and path == "/api/cash":
            u = self._owner(conn)
            d = self._json_body()
            kind = d.get("kind")
            if kind not in CASH_KINDS:
                raise ApiError(400, "Jenis catatan tidak valid")
            amount = to_int(d.get("amount"), "Jumlah", 1)
            if amount > 100000000000:
                raise ApiError(400, "Jumlah terlalu besar")
            cat = ""
            if kind == "biaya":
                cat = d.get("category")
                if cat not in BIAYA_CATS:
                    raise ApiError(400, "Pilih kategori biaya")
            note = clean_text(d.get("note"), "Catatan", 200)
            ts = date_to_ts(d.get("date"))
            if ts > int(time.time() * 1000) + 86400000:
                raise ApiError(400, "Tanggal tidak boleh di masa depan")
            ensure_month_open(conn, ts)
            cur = conn.execute("INSERT INTO cash_entries(ts,kind,category,amount,note,by_user) VALUES(?,?,?,?,?,?)", (ts, kind, cat, amount, note, u["name"]))
            return self._send(201, {"id": cur.lastrowid})

        m_cash = re.match(r"^/api/cash/(\d+)/void$", path)
        if method == "POST" and m_cash:
            u = self._owner(conn)
            row = conn.execute("SELECT * FROM cash_entries WHERE id=?", (int(m_cash.group(1)),)).fetchone()
            if not row:
                raise ApiError(404, "Catatan tidak ditemukan")
            if row["void_at"]:
                raise ApiError(400, "Catatan sudah dibatalkan")
            ensure_month_open(conn, row["ts"])
            conn.execute("UPDATE cash_entries SET void_at=?, void_by=? WHERE id=?", (int(time.time() * 1000), u["name"], row["id"]))
            return self._send(200, {"ok": True})

        if method == "POST" and path == "/api/assets":
            u = self._owner(conn)
            d = self._json_body()
            name = clean_text(d.get("name"), "Nama aset", 100, required=True)
            cost = to_int(d.get("cost"), "Harga beli", 1)
            if cost > 100000000000:
                raise ApiError(400, "Harga terlalu besar")
            life = to_int(d.get("lifeMonths"), "Umur pakai (bulan)", 1)
            if life > 600:
                raise ApiError(400, "Umur pakai maksimal 600 bulan")
            note = clean_text(d.get("note"), "Catatan", 200)
            ts = date_to_ts(d.get("date"))
            if ts > int(time.time() * 1000) + 86400000:
                raise ApiError(400, "Tanggal tidak boleh di masa depan")
            ensure_month_open(conn, ts)
            cur = conn.execute("INSERT INTO assets(name,cost,buy_ts,life_months,note,by_user) VALUES(?,?,?,?,?,?)", (name, cost, ts, life, note, u["name"]))
            return self._send(201, {"id": cur.lastrowid})

        m_as = re.match(r"^/api/assets/(\d+)/void$", path)
        if method == "POST" and m_as:
            u = self._owner(conn)
            row = conn.execute("SELECT * FROM assets WHERE id=?", (int(m_as.group(1)),)).fetchone()
            if not row:
                raise ApiError(404, "Aset tidak ditemukan")
            if row["void_at"]:
                raise ApiError(400, "Aset sudah dibatalkan")
            ensure_month_open(conn, row["buy_ts"])
            conn.execute("UPDATE assets SET void_at=?, void_by=? WHERE id=?", (int(time.time() * 1000), u["name"], row["id"]))
            return self._send(200, {"ok": True})

        if method == "GET" and path == "/api/assets":
            self._owner(conn)
            idx = asset_month_index(int(time.time() * 1000))
            return self._send(200, {"assets": [asset_row(a, idx) for a in conn.execute("SELECT * FROM assets ORDER BY buy_ts DESC, id DESC").fetchall()]})

        if method == "POST" and path == "/api/finance/close":
            u = self._owner(conn)
            d = self._json_body()
            ym = d.get("ym")
            y, m0 = ym_parse(ym)
            now_ym = ym_of_ts(int(time.time() * 1000))
            if ym >= now_ym:
                raise ApiError(400, "Bulan %s belum selesai. Tutup buku bisa dilakukan setelah bulan berakhir." % ym_label(ym))
            if conn.execute("SELECT 1 FROM month_close WHERE ym=?", (ym,)).fetchone():
                raise ApiError(400, "Bulan %s sudah ditutup" % ym_label(ym))
            f = month_finance(conn, ym)
            snap = {"net": f["pl"]["net"], "cashNet": f["cash"]["net"], "omzet": f["sales"]["omzet"], "status": f["status"], "pl": f["pl"], "cash": f["cash"]}
            conn.execute("INSERT INTO month_close(ym,closed_at,closed_by,snapshot) VALUES(?,?,?,?)", (ym, int(time.time() * 1000), u["name"], json.dumps(snap)))
            auto_backup()
            return self._send(200, month_finance(conn, ym))

        if method == "POST" and path == "/api/finance/reopen":
            self._owner(conn)
            ym = self._json_body().get("ym")
            ym_parse(ym)
            conn.execute("DELETE FROM month_close WHERE ym=?", (ym,))
            return self._send(200, month_finance(conn, ym))

        if method == "GET" and path == "/api/loans":
            self._owner(conn)
            people = loan_summary(conn)
            ents = conn.execute("SELECT * FROM loans ORDER BY ts DESC, id DESC LIMIT 300").fetchall()
            return self._send(200, {
                "people": people,
                "outstanding": sum(e["balance"] for e in people if e["balance"] > 0),
                "entries": [{"id": r["id"], "ts": r["ts"], "person": r["person"], "kind": r["kind"], "amount": r["amount"],
                             "note": r["note"] or "", "by": r["by_user"] or "", "voidAt": r["void_at"], "voidBy": r["void_by"] or ""} for r in ents]})

        if method == "POST" and path == "/api/loans":
            u = self._owner(conn)
            d = self._json_body()
            person = clean_text(d.get("person"), "Nama peminjam", 60, required=True)
            kind = d.get("kind")
            if kind not in ("pinjam", "bayar"):
                raise ApiError(400, "Jenis catatan tidak valid")
            amount = to_int(d.get("amount"), "Jumlah", 1)
            if amount > 1000000000:
                raise ApiError(400, "Jumlah terlalu besar")
            note = clean_text(d.get("note"), "Catatan", 200)
            if kind == "bayar":
                hit = next((e for e in loan_summary(conn) if loan_person_key(e["person"]) == loan_person_key(person)), None)
                bal = hit["balance"] if hit else 0
                if hit: person = hit["person"]  # samakan penulisan nama
                if bal <= 0:
                    raise ApiError(400, "%s tidak punya sisa pinjaman" % person)
                if amount > bal:
                    raise ApiError(400, "Pengembalian melebihi sisa pinjaman (sisa Rp %s)" % format(bal, ",").replace(",", "."))
            else:
                prior = next((e["person"] for e in loan_summary(conn) if loan_person_key(e["person"]) == loan_person_key(person)), None)
                if prior: person = prior  # samakan penulisan nama
            cur = conn.execute("INSERT INTO loans(ts,person,kind,amount,note,by_user) VALUES(?,?,?,?,?,?)",
                               (int(time.time() * 1000), person, kind, amount, note, u["name"]))
            bal = next((e["balance"] for e in loan_summary(conn) if loan_person_key(e["person"]) == loan_person_key(person)), 0)
            return self._send(201, {"id": cur.lastrowid, "person": person, "kind": kind, "amount": amount, "balance": bal})

        if method == "POST" and path == "/api/purchases/delete":
            self._owner(conn)
            d = self._json_body()
            ids = d.get("ids")
            if not isinstance(ids, list) or not ids or len(ids) > 200 or not all(isinstance(i, int) for i in ids):
                raise ApiError(400, "Pilih nota yang ingin dihapus.")
            revert = bool(d.get("revertStock"))
            deleted = reduced = clamped = 0
            conn.execute("BEGIN IMMEDIATE")
            try:
                for pid_ in ids:
                    if not conn.execute("SELECT 1 FROM purchases WHERE id=?", (pid_,)).fetchone():
                        continue
                    if revert:
                        for it in conn.execute("SELECT product_id,qty,factor FROM purchase_items WHERE purchase_id=?", (pid_,)).fetchall():
                            if not it["product_id"]:
                                continue
                            pr = conn.execute("SELECT stock FROM products WHERE id=?", (it["product_id"],)).fetchone()
                            if not pr:
                                continue
                            dq = it["qty"] * (it["factor"] or 1)
                            if pr["stock"] < dq:
                                clamped += 1
                            conn.execute("UPDATE products SET stock=? WHERE id=?", (max(0, pr["stock"] - dq), it["product_id"]))
                            reduced += 1
                    conn.execute("DELETE FROM purchase_items WHERE purchase_id=?", (pid_,))
                    conn.execute("DELETE FROM purchases WHERE id=?", (pid_,))
                    deleted += 1
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return self._send(200, {"deleted": deleted, "reduced": reduced, "clamped": clamped, "purchases": purchase_list(conn), "products": all_products(conn)})

        if method == "GET" and path == "/api/damages":
            self._owner(conn)
            qs = parse_qs(urlparse(self.path).query)
            now = int(time.time() * 1000)
            try:
                since = int(qs.get("since", ["0"])[0]); until = int(qs.get("until", [str(now + 86400000)])[0])
            except ValueError:
                raise ApiError(400, "Rentang tanggal tidak valid")
            ents = conn.execute("SELECT * FROM damages WHERE ts>=? AND ts<? ORDER BY ts DESC, id DESC LIMIT 500", (since, until)).fetchall()
            return self._send(200, {"entries": [damage_row(r) for r in ents], "totals": damage_totals(conn, since, until)})

        if method == "POST" and path == "/api/damages":
            u = self._owner(conn)
            d = self._json_body()
            pid = to_int(d.get("productId"), "Barang", 1)
            qty = to_int(d.get("qty"), "Jumlah", 1)
            if qty > 100000:
                raise ApiError(400, "Jumlah terlalu besar")
            reason = d.get("reason")
            if reason not in DAMAGE_REASONS:
                raise ApiError(400, "Alasan tidak valid")
            note = clean_text(d.get("note"), "Catatan", 200)
            conn.execute("BEGIN IMMEDIATE")
            try:
                p = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                if not p:
                    raise ApiError(404, "Barang tidak ditemukan")
                if p["stock"] < qty:
                    raise ApiError(400, "Stok %s hanya %d, tidak bisa mencatat %d. Perbaiki dulu stoknya di tab Produk." % (p["name"], p["stock"], qty))
                conn.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, pid))
                cur = conn.execute("INSERT INTO damages(ts,product_id,name,unit,qty,cost,reason,note,by_user) VALUES(?,?,?,?,?,?,?,?,?)",
                                   (int(time.time() * 1000), pid, p["name"], p["unit"], qty, p["cost"], reason, note, u["name"]))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return self._send(201, {"id": cur.lastrowid, "stock": p["stock"] - qty, "loss": p["cost"] * qty, "noCost": not p["cost"], "products": all_products(conn)})

        m_dmg = re.match(r"^/api/damages/(\d+)/void$", path)
        if method == "POST" and m_dmg:
            u = self._owner(conn)
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM damages WHERE id=?", (int(m_dmg.group(1)),)).fetchone()
                if not row:
                    raise ApiError(404, "Catatan tidak ditemukan")
                if row["void_at"]:
                    raise ApiError(400, "Catatan sudah dibatalkan")
                conn.execute("UPDATE damages SET void_at=?, void_by=? WHERE id=?", (int(time.time() * 1000), u["name"], row["id"]))
                pid = row["product_id"]
                if not pid:   # catatan hasil pulih backup: cari barang dengan nama yang sama
                    m = conn.execute("SELECT id FROM products WHERE lower(name)=lower(?)", (row["name"],)).fetchone()
                    pid = m["id"] if m else None
                if pid:
                    conn.execute("UPDATE products SET stock=stock+? WHERE id=?", (row["qty"], pid))   # stok dikembalikan
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return self._send(200, {"ok": True, "products": all_products(conn)})

        m_loan = re.match(r"^/api/loans/(\d+)/void$", path)
        if method == "POST" and m_loan:
            u = self._owner(conn)
            row = conn.execute("SELECT * FROM loans WHERE id=?", (int(m_loan.group(1)),)).fetchone()
            if not row:
                raise ApiError(404, "Catatan tidak ditemukan")
            if row["void_at"]:
                raise ApiError(400, "Catatan sudah dibatalkan")
            if row["kind"] == "pinjam":
                # pembatalan pinjaman tidak boleh membuat pengembalian melebihi sisa
                others = conn.execute("SELECT kind,amount FROM loans WHERE id<>? AND void_at IS NULL AND lower(trim(person))=lower(trim(?))", (row["id"], row["person"])).fetchall()
                bal = sum(o["amount"] if o["kind"] == "pinjam" else -o["amount"] for o in others)
                if bal < 0:
                    raise ApiError(400, "Batalkan dulu catatan pengembaliannya, karena pengembalian akan melebihi pinjaman")
            conn.execute("UPDATE loans SET void_at=?, void_by=? WHERE id=?", (int(time.time() * 1000), u["name"], row["id"]))
            return self._send(200, {"ok": True})
        return _NO

    def _api_toko(self, conn, method, path, qs):
        """Logo, promo, QRIS, status pemasangan, lisensi."""
        if method == "GET" and path == "/api/logo":
            data = get_setting(conn, "storeLogo") or ""
            m = re.match(r"data:(image/(?:png|jpeg));base64,(.+)$", data)
            if not m:
                raise ApiError(404, "Belum ada logo")
            self.send_response(200)
            body = base64.b64decode(m.group(2))
            self.send_header("Content-Type", m.group(1))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return

        if method == "PUT" and path == "/api/logo":
            self._owner(conn)
            data = str(self._json_body().get("logo") or "")
            if data:
                m = re.match(r"data:(image/(?:png|jpeg));base64,([A-Za-z0-9+/=]+)$", data)
                if not m or len(data) > 250_000:
                    raise ApiError(400, "Logo harus berupa gambar PNG atau JPG yang kecil.")
                raw = base64.b64decode(m.group(2))
                if not (raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8")):
                    raise ApiError(400, "Berkas bukan gambar yang valid.")
                set_setting(conn, "storeLogo", data)
            else:
                conn.execute("DELETE FROM settings WHERE key='storeLogo'")
            return self._send(200, public_settings(get_settings(conn)))

        if method == "PUT" and path == "/api/promos":
            self._owner(conn)
            d = self._json_body()
            lst = clean_promos(conn, d.get("promos"))
            set_setting(conn, "promos", json.dumps(lst))
            return self._send(200, {"promos": lst})

        if method == "GET" and path == "/api/qris":
            self._user(conn)
            data = get_setting(conn, "qrisImage") or ""
            m = re.match(r"data:(image/(?:png|jpeg));base64,(.+)$", data)
            if not m:
                raise ApiError(404, "QRIS belum diatur")
            body = base64.b64decode(m.group(2))
            self.send_response(200)
            self.send_header("Content-Type", m.group(1))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if method == "PUT" and path == "/api/qris":
            self._owner(conn)
            d = self._json_body()
            data = str(d.get("image") or "")
            if data:
                m = re.match(r"data:(image/(?:png|jpeg));base64,([A-Za-z0-9+/=]+)$", data)
                if not m or len(data) > 900_000:
                    raise ApiError(400, "Gambar QRIS harus PNG atau JPG (maksimal sekitar 650 KB).")
                raw = base64.b64decode(m.group(2))
                if not (raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8")):
                    raise ApiError(400, "Berkas bukan gambar yang valid.")
                set_setting(conn, "qrisImage", data)
                set_setting(conn, "qrisName", clean_text(d.get("name"), "Nama QRIS", 60))
            else:
                conn.execute("DELETE FROM settings WHERE key IN ('qrisImage','qrisName')")
            return self._send(200, public_settings(get_settings(conn)))

        if method == "GET" and path == "/api/setup-status":
            u = self._owner(conn)
            s = get_settings(conn)
            return self._send(200, {
                "products": conn.execute("SELECT COUNT(*) FROM products").fetchone()[0],
                "kasir": conn.execute("SELECT COUNT(*) FROM users WHERE active=1 AND role='kasir'").fetchone()[0],
                "named": s.get("storeName", "") not in ("", "Toko Saya", "Toko"),
                "logo": bool(get_setting(conn, "storeLogo")),
                "backup": bool((s.get("backupDir") or "").strip()),
                "recovery": bool(get_setting(conn, "recovery:%d" % u["id"])),
                "dismissed": get_setting(conn, "setupDismissed") == "1",
            })

        if method == "POST" and path == "/api/setup-status/dismiss":
            self._owner(conn)
            set_setting(conn, "setupDismissed", "1")
            return self._send(200, {"ok": True})

        if method == "GET" and path == "/api/license":
            return self._send(200, license_status(conn))
        if method == "POST" and path == "/api/license":
            self._owner(conn)
            key = str(self._json_body().get("key", "")).strip()
            p, err = lisensi.verify(key, license_status(conn)["installId"])
            if err:
                raise ApiError(400, err)
            set_setting(conn, "licenseKey", "".join(key.split()))
            return self._send(200, license_status(conn))
        return _NO

    def _api_auth(self, conn, method, path, qs):
        """Akun dan masuk (tanpa sesi)."""
        # ---- akun (tanpa sesi)
        if method == "GET" and path == "/api/auth/status":
            local = self.client_address and self.client_address[0] in ("127.0.0.1", "::1")
            urows = conn.execute("SELECT id,name,role FROM users WHERE active=1 ORDER BY role='owner' DESC, name").fetchall()
            if not local:   # perangkat lain di Wi-Fi: nama saja, tanpa peran dan tanpa urutan yang membocorkan siapa pemilik
                urows = sorted(urows, key=lambda r: r["name"].lower())
            return self._send(200, {
                "configured": conn.execute("SELECT 1 FROM users WHERE active=1 AND role='owner'").fetchone() is not None,
                "storeName": get_settings(conn)["storeName"],
                "defaultTheme": public_settings(get_settings(conn))["defaultTheme"],
                "seeded": seeded(conn),
                "users": [user_public(r) if local else {"id": r["id"], "name": r["name"], "role": "user"} for r in urows],
            })

        if method == "POST" and path == "/api/auth/setup":
            if conn.execute("SELECT 1 FROM users WHERE active=1 AND role='owner'").fetchone():
                raise ApiError(409, "Pemilik sudah terdaftar. Silakan masuk.")
            d = self._json_body()
            conn.execute("BEGIN IMMEDIATE")
            try:
                if "storeName" in d and str(d["storeName"]).strip():
                    conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('storeName',?)", (clean_text(d["storeName"], "Nama toko", 80, default="Toko"),))
                uid = make_user(conn, d.get("name") or "Pemilik", "owner", d.get("pin"))
                if not seeded(conn):
                    if d.get("starter") == "contoh":
                        seed_products_tx(conn)
                    conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('seeded','1')")
                token = new_session(conn, uid)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            u = conn.execute("SELECT id,name,role,weak FROM users WHERE id=?", (uid,)).fetchone()
            code = new_recovery_code(conn, uid)
            return self._send(201, {"token": token, "user": user_public(u), "weak": bool(u["weak"]), "recoveryCode": code})

        if method == "GET" and path == "/api/auth/reset-request":
            iid = license_status(conn)["installId"]
            return self._send(200, {"request": "%s/%s" % (iid, reset_nonce(conn)), "installId": iid})

        if method == "POST" and path == "/api/auth/reset-pin":
            d = self._json_body()
            ip = self._ip()
            throttle_check(ip, "reset-pin")
            try:
                uid = int(d.get("userId"))
            except Exception:
                raise ApiError(400, "Pilih akun pemilik")
            u = conn.execute("SELECT * FROM users WHERE id=? AND active=1 AND role='owner'", (uid,)).fetchone()
            if not u:
                raise ApiError(403, "Hanya akun pemilik yang bisa diatur ulang di sini. Kasir meminta pemilik mengatur PIN-nya.")
            clean_pin(d.get("pin"))
            if d.get("resetKey"):
                err = lisensi.verify_reset(d.get("resetKey"), license_status(conn)["installId"], (get_setting(conn, "resetNonce") or "").split("|")[0])
                ok = not err
                msg = err
            else:
                ok = check_recovery(conn, uid, d.get("code", ""))
                msg = "Kode pemulihan salah."
            if not ok:
                throttle_fail(ip, "reset-pin")
                raise ApiError(403, msg)
            throttle_ok(ip, "reset-pin")
            set_user_pin(conn, uid, d.get("pin"))
            if d.get("resetKey"):
                conn.execute("DELETE FROM settings WHERE key='resetNonce'")
            code = new_recovery_code(conn, uid)
            u = conn.execute("SELECT id,name,role,weak FROM users WHERE id=?", (uid,)).fetchone()
            return self._send(200, {"token": new_session(conn, uid), "user": user_public(u), "weak": False, "recoveryCode": code})

        if method == "POST" and path == "/api/auth/login":
            d = self._json_body()
            try:
                uid = int(d.get("userId"))
            except Exception:
                raise ApiError(400, "Pilih nama pengguna")
            ip = self._ip()
            throttle_check(ip, uid)
            u = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
            if not u or not check_pin(u, d.get("pin", "")):
                throttle_fail(ip, uid)
                raise ApiError(401, "PIN salah. Coba lagi.")
            throttle_ok(ip, uid)
            pin_s = re.sub(r"\D", "", str(d.get("pin", "")))
            wk = 1 if weak_pin(pin_s, u["role"]) else 0
            if len(u["salt"]) < 64:   # PIN lama: simpan ulang dengan KDF yang lebih kuat (PIN yang sama)
                salt = new_salt()
                conn.execute("UPDATE users SET salt=?, pin_hash=?, weak=? WHERE id=?", (salt, hash_pin(pin_s, salt), wk, u["id"]))
            elif wk != u["weak"]:
                conn.execute("UPDATE users SET weak=? WHERE id=?", (wk, u["id"]))
            token = new_session(conn, u["id"])
            return self._send(200, {"token": token, "user": user_public(u), "weak": bool(wk)})

        if method == "POST" and path == "/api/auth/logout":
            tok = self.headers.get("X-Session", "")
            if tok:
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(tok.encode()).hexdigest(),))
            return self._send(200, {"ok": True})

        if method == "GET" and path == "/api/auth/me":
            u = self._user(conn)
            return self._send(200, {"user": user_public(u), "weak": bool(u["weak"])})

        if method == "POST" and path == "/api/auth/change-pin":
            u = self._user(conn)
            d = self._json_body()
            full = conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
            throttle_check(self._ip(), "chg%d" % u["id"])
            if not check_pin(full, d.get("oldPin", "")):
                throttle_fail(self._ip(), "chg%d" % u["id"])
                raise ApiError(400, "PIN lama salah")
            throttle_ok(self._ip(), "chg%d" % u["id"])
            set_user_pin(conn, u["id"], d.get("newPin"))
            return self._send(200, {"token": new_session(conn, u["id"])})

        if method == "POST" and path == "/api/auth/recovery-code":
            u = self._user(conn)
            if u["role"] != "owner":
                raise ApiError(403, "Hanya pemilik")
            d = self._json_body()
            full = conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
            throttle_check(self._ip(), "rc%d" % u["id"])
            if not check_pin(full, d.get("pin", "")):
                throttle_fail(self._ip(), "rc%d" % u["id"])
                raise ApiError(400, "PIN salah")
            throttle_ok(self._ip(), "rc%d" % u["id"])
            return self._send(200, {"code": new_recovery_code(conn, u["id"])})

        if method == "POST" and path == "/api/auth/approve":
            self._user(conn)
            name = verify_owner_pin(conn, str(self._json_body().get("pin", "")), self._ip())
            return self._send(200, {"ok": True, "by": name})
        return _NO

    def _api_kasir(self, conn, method, path, qs):
        """Data kasir: laci, penjualan, ocr, tertahan."""
        if method == "GET" and path == "/api/state":
            me = self._user(conn)
            prods = all_products(conn)
            if me["role"] != "owner":
                for pr in prods:
                    pr["cost"] = 0   # kasir tidak perlu (dan tidak boleh) melihat harga modal
            return self._send(200, {"promos": get_promos(conn), "products": prods, "settings": public_settings(get_settings(conn)), "lastNo": last_sale_no(conn), "drawer": {str(k): v for k, v in drawer_counts(conn).items()}})

        if method == "GET" and path == "/api/drawer":
            self._store(conn)
            c = drawer_counts(conn)
            log = [{"ts": r["ts"], "by": r["by_user"] or "", "before": r["before_total"], "after": r["after_total"], "note": r["note"] or ""}
                   for r in conn.execute("SELECT * FROM drawer_log ORDER BY id DESC LIMIT 15")]
            return self._send(200, {"counts": {str(k): v for k, v in c.items()}, "total": drawer_total(c), "log": log})

        if method == "POST" and path == "/api/drawer/count":
            u = self._store(conn)
            d = self._json_body()
            new = clean_notes(d.get("counts"))
            if new is None:
                raise ApiError(400, "Jumlah lembar tidak valid")
            note = clean_text(d.get("note"), "Catatan", 200)
            conn.execute("BEGIN IMMEDIATE")
            try:
                before = drawer_total(drawer_counts(conn))
                for dn in DENOMS:
                    conn.execute("INSERT INTO drawer(denom,cnt) VALUES(?,?) ON CONFLICT(denom) DO UPDATE SET cnt=excluded.cnt", (dn, new.get(dn, 0)))
                after = drawer_total(drawer_counts(conn))
                conn.execute("INSERT INTO drawer_log(ts,by_user,before_total,after_total,note) VALUES(?,?,?,?,?)", (int(time.time() * 1000), u["name"], before, after, note))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return self._send(200, {"counts": {str(k): v for k, v in drawer_counts(conn).items()}, "total": after, "diff": after - before})

        if method == "GET" and path == "/api/reports/trend":
            self._owner(conn)
            try:
                tz = max(-840, min(840, int(qs.get("tz", ["0"])[0] or 0)))
            except ValueError:
                tz = 0
            return self._send(200, {"days": sales_trend(conn, tz)})

        if method == "GET" and path == "/api/sales":
            self._owner(conn)
            since = int(qs.get("since", ["0"])[0] or 0)
            until = int(qs.get("until", ["0"])[0] or 0)
            limit = int(qs.get("limit", ["2000"])[0] or 0)
            inc = qs.get("include_void", ["0"])[0] == "1"
            return self._send(200, {"sales": load_sales(conn, since or None, limit or None, until or None, inc)})

        if method == "POST" and path == "/api/sales":
            me = self._store(conn)
            require_license(conn)
            body = self._json_body()
            ok = me["role"] == "owner" or get_settings(conn).get("kasirPriceEdit") == "1"
            if not ok and body.get("approvalPin"):
                verify_owner_pin(conn, str(body.get("approvalPin")), self._ip())
                ok = True
            res = create_sale(conn, body, me, ok)
            if me["role"] != "owner":
                for it in res["sale"]["items"]:
                    it["cost"] = 0
            return self._send(201, res)

        if method == "GET" and path == "/api/favorites":
            self._user(conn)
            return self._send(200, {"ids": favorites(conn)})

        mv = re.fullmatch(r"/api/sales/(\d+)/void", path)
        if mv and method == "POST":
            me = self._owner(conn)
            reason = clean_text(self._json_body().get("reason"), "Alasan", 200, default="")
            return self._send(200, void_sale(conn, int(mv.group(1)), reason, me["name"]))

        if method == "POST" and path == "/api/ocr":
            self._user(conn)
            data = str(self._json_body().get("image") or "")
            if data.startswith("data:") and "," in data[:200]:
                data = data.split(",", 1)[1]
            try:
                raw = base64.b64decode(data)
            except Exception:
                raw = b""
            if not raw:
                raise ApiError(400, "Gambar tidak valid")
            try:
                return self._send(200, ocr_topup.read_screenshot(raw))
            except ocr_topup.OcrUnavailable as e:
                raise ApiError(501, str(e))
            except ValueError as e:
                raise ApiError(400, str(e))

        if method == "GET" and path == "/api/held":
            self._user(conn)
            return self._send(200, {"held": held_list(conn)})

        if method == "POST" and path == "/api/held":
            me = self._store(conn)
            held_add(conn, self._json_body(), me)
            return self._send(201, {"held": held_list(conn)})

        mh = re.fullmatch(r"/api/held/(\d+)", path)
        if mh and method == "DELETE":
            self._user(conn)
            cur = conn.execute("DELETE FROM held WHERE id=?", (int(mh.group(1)),))
            if cur.rowcount == 0:
                raise ApiError(404, "Transaksi tertahan ini sudah dilanjutkan atau dihapus di perangkat lain")
            return self._send(200, {"held": held_list(conn)})
        return _NO

    def _api_buku(self, conn, method, path, qs):
        """Buku pulsa & token, kas usaha, pelanggan."""
        if method == "GET" and path == "/api/svclog":
            me = self._user(conn)
            ym = qs.get("month", [ym_of_ts(int(time.time() * 1000))])[0]
            return self._send(200, svc_list(conn, ym, qs.get("q", [""])[0], me["role"] in ("owner", "mitra")))

        if method == "GET" and path == "/api/svclog/lookup":
            self._user(conn)
            return self._send(200, svc_lookup(conn, qs.get("target", [""])[0]))

        if method == "GET" and path == "/api/svclog/price":
            me = self._user(conn)
            sell, cost = svc_last_price(conn, qs.get("kind", ["pulsa"])[0], qs.get("provider", [""])[0], int(qs.get("amount", ["0"])[0] or 0))
            out = {"sell": sell}
            if me["role"] in ("owner", "mitra"):
                out["cost"] = cost
            return self._send(200, out)

        if method == "POST" and path == "/api/svclog":
            me = self._user(conn)
            kind, target, amount, provider, note, t, cid, sell, cost = svc_clean(conn, self._json_body(), me)
            cur = conn.execute("INSERT INTO svc_log(time,kind,target,amount,provider,note,customer_id,by_user,sell,cost) VALUES(?,?,?,?,?,?,?,?,?,?)",
                               (t, kind, target, amount, provider, note, cid, me["name"], sell, cost))
            auto_backup()
            return self._send(201, {"id": cur.lastrowid})

        if method == "GET" and path == "/api/biz":
            self._biz(conn)
            return self._send(200, biz_summary(conn, qs.get("month", [ym_of_ts(int(time.time() * 1000))])[0]))

        if method == "POST" and path == "/api/biz/cash":
            me = self._biz(conn)
            d = self._json_body()
            kind = str(d.get("kind", ""))
            if kind not in BIZ_KINDS:
                raise ApiError(400, "Jenis tidak valid")
            amount = to_int(d.get("amount"), "Jumlah", 1)
            tt = biz_totals(conn)
            if kind == "tarik_untung" and amount > tt["sisaUntung"]:
                raise ApiError(400, "Jumlah melebihi untung yang tersedia (%s)" % rupiah(max(0, tt["sisaUntung"])))
            if kind == "tarik_modal" and amount > tt["modal"]:
                raise ApiError(400, "Jumlah melebihi modal yang tercatat (%s)" % rupiah(max(0, tt["modal"])))
            cur = conn.execute("INSERT INTO biz_cash(time,kind,amount,note,by_user) VALUES(?,?,?,?,?)",
                               (int(d.get("time") or 0) or int(time.time() * 1000), kind, amount, clean_text(d.get("note"), "Catatan", 120), me["name"]))
            auto_backup()
            return self._send(201, {"id": cur.lastrowid})

        mbc = re.fullmatch(r"/api/biz/cash/(\d+)", path)
        if mbc and method == "DELETE":
            self._biz(conn)
            conn.execute("DELETE FROM biz_cash WHERE id=?", (int(mbc.group(1)),))
            return self._send(200, {"ok": True})

        if method == "GET" and path == "/api/customers":
            self._user(conn)
            return self._send(200, {"customers": customers_list(conn, qs.get("q", [""])[0])})

        if method == "POST" and path == "/api/customers":
            self._user(conn)
            d = self._json_body()
            name = clean_text(d.get("name"), "Nama pelanggan", 60, required=True)
            cur = conn.execute("INSERT INTO customers(name,phone,note,created) VALUES(?,?,?,?)",
                               (name, norm_target(d.get("phone")), clean_text(d.get("note"), "Catatan", 200), int(time.time() * 1000)))
            return self._send(201, {"id": cur.lastrowid})
        return _NO

    def _api_pemilik(self, conn, method, path, qs):
        """Khusus pemilik: akun, pelanggan, catatan layanan."""
        # ---- di bawah ini khusus pemilik
        ms = re.fullmatch(r"/api/svclog/(\d+)", path)
        if ms:
            self._owner(conn)
            sid = int(ms.group(1))
            if method == "DELETE":
                conn.execute("DELETE FROM svc_log WHERE id=?", (sid,))
                return self._send(200, {"ok": True})
            if method == "PUT":
                me = self._user(conn)
                d = self._json_body()
                old = conn.execute("SELECT time FROM svc_log WHERE id=?", (sid,)).fetchone()
                if not old:
                    raise ApiError(404, "Catatan tidak ditemukan")
                if not d.get("time"):
                    d["time"] = old["time"]
                kind, target, amount, provider, note, t, cid, sell, cost = svc_clean(conn, d, me)
                conn.execute("UPDATE svc_log SET time=?,kind=?,target=?,amount=?,provider=?,note=?,customer_id=?,sell=?,cost=? WHERE id=?", (t, kind, target, amount, provider, note, cid, sell, cost, sid))
                return self._send(200, {"ok": True})
        mc = re.fullmatch(r"/api/customers/(\d+)", path)
        if mc:
            self._owner(conn)
            cid = int(mc.group(1))
            if method == "DELETE":
                conn.execute("UPDATE svc_log SET customer_id=NULL WHERE customer_id=?", (cid,))
                conn.execute("DELETE FROM customers WHERE id=?", (cid,))
                return self._send(200, {"ok": True})
            if method == "PUT":
                d = self._json_body()
                conn.execute("UPDATE customers SET name=?,phone=?,note=? WHERE id=?", (clean_text(d.get("name"), "Nama pelanggan", 60, required=True),
                             norm_target(d.get("phone")), clean_text(d.get("note"), "Catatan", 200), cid))
                return self._send(200, {"ok": True})
        if method == "GET" and path == "/api/users":
            self._owner(conn)
            return self._send(200, {"users": list_users(conn)})

        if method == "POST" and path == "/api/users":
            self._owner(conn)
            d = self._json_body()
            conn.execute("BEGIN IMMEDIATE")
            try:
                make_user(conn, d.get("name"), d.get("role", "kasir"), d.get("pin"))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            return self._send(201, {"users": list_users(conn)})

        mu = re.fullmatch(r"/api/users/(\d+)", path)
        if mu and method in ("PUT", "DELETE"):
            me = self._owner(conn)
            uid = int(mu.group(1))
            target = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not target:
                raise ApiError(404, "Pengguna tidak ditemukan")
            conn.execute("BEGIN IMMEDIATE")
            try:
                if method == "DELETE":
                    if uid == me["id"]:
                        raise ApiError(400, "Anda tidak bisa menghapus akun yang sedang dipakai")
                    if target["role"] == "owner" and count_owners(conn, uid) == 0:
                        raise ApiError(400, "Harus ada minimal satu pemilik")
                    conn.execute("DELETE FROM users WHERE id=?", (uid,))
                else:
                    d = self._json_body()
                    if "name" in d:
                        nm = clean_text(d["name"], "Nama", 30, required=True)
                        if conn.execute("SELECT 1 FROM users WHERE name=? AND id<>?", (nm, uid)).fetchone():
                            raise ApiError(400, "Sudah ada pengguna dengan nama itu")
                        conn.execute("UPDATE users SET name=? WHERE id=?", (nm, uid))
                    if "role" in d:
                        if d["role"] not in ROLES:
                            raise ApiError(400, "Peran tidak valid")
                        if d["role"] != target["role"]:
                            if uid == me["id"]:
                                raise ApiError(400, "Anda tidak bisa mengubah peran akun sendiri")
                            if target["role"] == "owner" and count_owners(conn, uid) == 0:
                                raise ApiError(400, "Harus ada minimal satu pemilik")
                            conn.execute("UPDATE users SET role=? WHERE id=?", (d["role"], uid))
                            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
                    if "active" in d:
                        act = 1 if d["active"] else 0
                        if not act:
                            if uid == me["id"]:
                                raise ApiError(400, "Anda tidak bisa menonaktifkan akun yang sedang dipakai")
                            if target["role"] == "owner" and count_owners(conn, uid) == 0:
                                raise ApiError(400, "Harus ada minimal satu pemilik")
                            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
                        conn.execute("UPDATE users SET active=? WHERE id=?", (act, uid))
                    if d.get("pin"):
                        set_user_pin(conn, uid, d["pin"])
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            return self._send(200, {"users": list_users(conn)})

        if method == "POST" and path == "/api/products":
            self._owner(conn)
            body_in = self._json_body()
            d = clean_product(body_in)
            check_duplicate(conn, d["name"])
            check_duplicate_barcode(conn, d["barcode"])
            units_in = clean_units(body_in.get("units"), d["unit"])
            cur = conn.execute(
                "INSERT INTO products(name,cat,unit,cost,price,stock,barcode) VALUES(?,?,?,?,?,?,?)",
                (d["name"], d["cat"], d["unit"], d["cost"], d["price"], d["stock"], d["barcode"]),
            )
            save_units(conn, cur.lastrowid, units_in)
            return self._send(201, one_product(conn, cur.lastrowid))
        return _NO

    def _api_data(self, conn, method, path, qs):
        """Produk, foto, pengaturan, cadangan, reset."""
        m = re.fullmatch(r"/api/photo/(\d+)", path)
        if m and method == "GET":
            row = conn.execute("SELECT mime,data FROM product_photos WHERE product_id=?", (int(m.group(1)),)).fetchone()
            if not row:
                raise ApiError(404, "Belum ada foto")
            body = bytes(row["data"])
            self.send_response(200)
            self.send_header("Content-Type", row["mime"])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(body)
            return

        m = re.fullmatch(r"/api/products/(\d+)/photo", path)
        if m and method in ("PUT", "DELETE"):
            self._owner(conn)
            pid = int(m.group(1))
            if not conn.execute("SELECT 1 FROM products WHERE id=?", (pid,)).fetchone():
                raise ApiError(404, "Barang tidak ditemukan")
            if method == "DELETE":
                conn.execute("DELETE FROM product_photos WHERE product_id=?", (pid,))
            else:
                data = str(self._json_body().get("photo") or "")
                mm = re.match(r"data:(image/(?:jpeg|webp|png));base64,([A-Za-z0-9+/=]+)$", data)
                if not mm or len(data) > 200_000:
                    raise ApiError(400, "Foto harus berupa gambar JPG, PNG, atau WebP yang kecil.")
                raw = base64.b64decode(mm.group(2))
                ok = raw.startswith(b"\xff\xd8") or raw.startswith(b"\x89PNG") or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
                if not ok:
                    raise ApiError(400, "Berkas bukan gambar yang valid.")
                conn.execute(
                    "INSERT INTO product_photos(product_id,mime,data,ver) VALUES(?,?,?,?) "
                    "ON CONFLICT(product_id) DO UPDATE SET mime=excluded.mime,data=excluded.data,ver=excluded.ver",
                    (pid, mm.group(1), raw, int(time.time())),
                )
            return self._send(200, one_product(conn, pid))

        m = re.fullmatch(r"/api/products/(\d+)", path)
        if m:
            pid = int(m.group(1))
            self._owner(conn)
            row = conn.execute("SELECT " + PRODUCT_COLS + " FROM products WHERE id=?", (pid,)).fetchone()
            if not row:
                raise ApiError(404, "Barang tidak ditemukan")
            if method == "PUT":
                body_in = self._json_body()
                d = clean_product(body_in, product_dict(row))
                check_duplicate(conn, d["name"], pid)
                check_duplicate_barcode(conn, d["barcode"], pid)
                units_in = clean_units(body_in.get("units"), d["unit"]) if "units" in body_in else None
                conn.execute(
                    "UPDATE products SET name=?,cat=?,unit=?,cost=?,price=?,stock=?,barcode=? WHERE id=?",
                    (d["name"], d["cat"], d["unit"], d["cost"], d["price"], d["stock"], d["barcode"], pid),
                )
                if units_in is not None:
                    save_units(conn, pid, units_in)
                return self._send(200, one_product(conn, pid))
            if method == "DELETE":
                conn.execute("DELETE FROM product_photos WHERE product_id=?", (pid,))
                conn.execute("DELETE FROM product_units WHERE product_id=?", (pid,))
                conn.execute("DELETE FROM products WHERE id=?", (pid,))
                return self._send(200, {"ok": True})

        if method == "PUT" and path == "/api/settings":
            self._owner(conn)
            d = self._json_body()
            name = clean_text(d.get("storeName"), "Nama toko", 80, default="Toko")
            low = to_int(d.get("lowStock", 3), "Batas stok")
            pairs = [("storeName", name), ("lowStock", str(low))]
            if "kasirPriceEdit" in d:
                pairs.append(("kasirPriceEdit", "1" if d["kasirPriceEdit"] else "0"))
            if "legacyTopup" in d:
                pairs.append(("legacyTopup", "1" if d["legacyTopup"] else "0"))
            if "lanAccess" in d:
                pairs.append(("lanAccess", "1" if d["lanAccess"] else "0"))
            if "lanHttpsOnly" in d:
                pairs.append(("lanHttpsOnly", "1" if d["lanHttpsOnly"] else "0"))
            if "menuOrder" in d:
                mo = d.get("menuOrder")
                if not isinstance(mo, list) or len(mo) > 40:
                    raise ApiError(400, "Urutan menu tidak valid")
                seen = []
                for k in mo:
                    if isinstance(k, str) and k in MENU_KEYS and k not in seen:
                        seen.append(k)
                pairs.append(("menuOrder", ",".join(seen)))
            if "defaultTheme" in d:
                th = str(d.get("defaultTheme") or "")
                if th and not THEME_RE.fullmatch(th):
                    raise ApiError(400, "Tema tidak valid")
                pairs.append(("defaultTheme", th))
            if "viewMode" in d:
                pairs.append(("viewMode", "foto" if d.get("viewMode") == "foto" else "ringkas"))
            if "storeInfo" in d:
                pairs.append(("storeInfo", clean_multiline(d.get("storeInfo"), 200)))
            if "receiptFooter" in d:
                pairs.append(("receiptFooter", clean_text(d.get("receiptFooter"), "Catatan struk", 100)))
            fees = d.get("fees")
            if isinstance(fees, dict):
                for fk, sk in (("ewallet", "feeEwallet"), ("pulsa", "feePulsa"), ("pulsaHigh", "feePulsaHigh"), ("token", "feeToken"), ("transfer", "feeTransfer"), ("tarik", "feeTarik")):
                    if fk in fees:
                        pairs.append((sk, str(to_int(fees[fk], "Biaya admin"))))
            conn.execute("BEGIN IMMEDIATE")
            for k, v in pairs:
                conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, v))
            conn.execute("COMMIT")
            LAN["https_only"] = get_settings(conn).get("lanHttpsOnly") == "1"
            return self._send(200, public_settings(get_settings(conn)))

        if method == "GET" and path == "/api/backup-target":
            self._owner(conn)
            return self._send(200, ext_status(conn))

        if method == "PUT" and path == "/api/backup-target":
            self._owner(conn)
            d = clean_dir(self._json_body().get("dir"))
            if d:
                if not os.path.isdir(d):
                    parent = os.path.dirname(d.rstrip("/\\"))
                    if parent and os.path.isdir(parent):
                        try:
                            os.makedirs(d, exist_ok=True)
                        except OSError as e:
                            raise ApiError(400, "Tidak bisa membuat folder: " + friendly_os_error(e))
                    else:
                        raise ApiError(400, "Folder tidak ditemukan. Cek huruf drive atau lokasinya, dan pastikan flashdisk sudah dicolok.")
                try:
                    probe = os.path.join(d, ".uji-tulis")
                    with open(probe, "w") as f:
                        f.write("ok")
                    os.remove(probe)
                except OSError as e:
                    raise ApiError(400, "Folder tidak bisa ditulisi: " + friendly_os_error(e))
            set_setting(conn, "backupDir", d)
            set_setting(conn, "backupLastErr", "")
            if not d:
                set_setting(conn, "backupLastOk", 0)
            else:
                ext_backup(force=True)
            return self._send(200, ext_status(conn))

        if method == "POST" and path == "/api/backup-target/run":
            self._owner(conn)
            if not ext_status(conn)["dir"]:
                raise ApiError(400, "Folder cadangan belum diatur")
            ext_backup(force=True)
            return self._send(200, ext_status(conn))

        if method == "GET" and path == "/api/audit":
            self._owner(conn)
            if not akt:
                raise ApiError(501, "Log aktivitas butuh satu pembaruan lagi: jalankan perbarui.py sekali lagi dengan berkas zip yang sama, lalu mulai ulang server.")
            q = {k: (v[0] if v else "") for k, v in qs.items()}
            try:
                res = akt.cari(conn, q)
            except ValueError:
                raise ApiError(400, "Filter tidak valid")
            res["users"] = akt.daftar_pengguna(conn)
            res["cats"] = akt.KATEGORI
            return self._send(200, res)

        if method == "GET" and path == "/api/audit/verify":
            self._owner(conn)
            if not akt:
                raise ApiError(501, "Log aktivitas belum tersedia.")
            return self._send(200, akt.periksa_keutuhan(conn))

        if method == "GET" and path == "/api/backups":
            self._owner(conn)
            s = get_settings(conn)
            try:
                last = int(s.get("dailyLastOk") or 0)
            except ValueError:
                last = 0
            return self._send(200, {"items": list_backups(), "lastOk": last, "lastErr": s.get("dailyLastErr", ""), "lastName": s.get("dailyLastName", ""),
                                    "keepDays": KEEP_DAILY_DAYS, "keepMonthly": KEEP_MONTHLY})

        if method == "POST" and path == "/api/backups/run":
            self._owner(conn)
            ok = daily_backup(force=True)
            latest_backup()
            if ok is False:
                raise ApiError(500, "Cadangan gagal dibuat. Lihat catatan di bawah atau Log aktivitas.")
            return self._send(200, {"ok": True})

        mb = re.fullmatch(r"/api/backups/file", path)
        if mb and method in ("GET", "POST"):
            me = self._owner(conn)
            d = self._json_body() if method == "POST" else {}
            name = str((d.get("name") if method == "POST" else (qs.get("name") or [""])[0]) or "")
            if not (DAILY_RE.fullmatch(name) or name == LATEST_NAME or re.fullmatch(r"sebelum-[a-z]+-\d{8}-\d{6}\.db", name)):
                raise ApiError(400, "Nama salinan tidak valid")
            fp = os.path.join(BACKUP_DIR, name)
            if not os.path.isfile(fp):
                raise ApiError(404, "Salinan tidak ditemukan")
            if method == "GET":
                with open(fp, "rb") as f:
                    raw = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            verify_owner_pin(conn, str(d.get("pin", "")), self._ip())
            restore_db_file(conn, fp)
            return self._send(200, {"ok": True, "relogin": True})

        if method == "GET" and path == "/api/backup":
            self._owner(conn)
            return self._send(200, dump(conn))

        if method == "GET" and path == "/api/backup-db":
            self._owner(conn)
            raw = export_db_bytes(conn)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return

        if method == "POST" and path == "/api/restore-db":
            self._owner(conn)
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            if n <= 0:
                raise ApiError(400, "Berkas kosong.")
            if n > MAX_DB_UPLOAD:
                raise ApiError(413, "Berkas terlalu besar.")
            self._body_read = True
            os.makedirs(DATA_DIR, exist_ok=True)
            fd, tmp = tempfile.mkstemp(suffix=".db", dir=DATA_DIR)
            try:
                with os.fdopen(fd, "wb") as f:
                    left = n
                    while left > 0:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            raise ApiError(400, "Unggahan terputus. Coba lagi.")
                        f.write(chunk)
                        left -= len(chunk)
                restore_db_file(conn, tmp)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            return self._send(200, {"ok": True, "relogin": True})

        if method == "POST" and path == "/api/restore":
            self._owner(conn)
            relogin = restore(conn, self._json_body())
            return self._send(200, {"ok": True, "relogin": bool(relogin)})

        if method == "POST" and path == "/api/reset":
            me = self._owner(conn)
            full = conn.execute("SELECT * FROM users WHERE id=?", (me["id"],)).fetchone()
            ip = self._ip()
            throttle_check(ip, "reset%d" % me["id"])
            if not check_pin(full, str(self._json_body().get("pin", ""))):
                throttle_fail(ip, "reset%d" % me["id"])
                raise ApiError(403, "PIN salah. Data tidak dihapus.")
            throttle_ok(ip, "reset%d" % me["id"])
            reset_all(conn)
            return self._send(200, {"ok": True})
        return _NO



class QuietHTTPServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    MAX_CONN, MAX_PER_IP = 120, 24
    _slots = threading.BoundedSemaphore(MAX_CONN)
    _per_ip = {}
    _ip_lock = threading.Lock()

    def process_request(self, request, client_address):
        ip = client_address[0] if client_address else "?"
        if not self._slots.acquire(blocking=False):
            return self._refuse(request)
        with self._ip_lock:
            n = self._per_ip.get(ip, 0)
            if n >= self.MAX_PER_IP and ip not in ("127.0.0.1", "::1"):
                self._slots.release()
                return self._refuse(request)
            self._per_ip[ip] = n + 1
        try:
            super().process_request(request, client_address)
        except Exception:
            self._done(ip)
            raise

    def _refuse(self, request):
        try:
            request.close()
        except OSError:
            pass

    def _done(self, ip):
        with self._ip_lock:
            n = self._per_ip.get(ip, 1) - 1
            if n <= 0:
                self._per_ip.pop(ip, None)
            else:
                self._per_ip[ip] = n
        self._slots.release()

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done(client_address[0] if client_address else "?")

    """Perangkat (HP/tablet) kadang memutus koneksi mendadak - layar terkunci,
    pindah Wi-Fi, aplikasi ditutup, dsb. Ini normal dan tidak merusak data,
    jadi jangan dicetak sebagai jejak error yang menakutkan di jendela server."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError, ssl.SSLError)):
            return
        traceback.print_exc()


class TLSServer(QuietHTTPServer):
    """Server HTTPS. Peramban HP hanya mau memakai kamera di alamat https://.
    Jabat tangan TLS dilakukan di thread masing-masing koneksi, supaya satu
    koneksi lambat/ditolak tidak menahan koneksi lain."""

    ssl_context = None

    def finish_request(self, request, client_address):
        request.settimeout(15)
        conn = self.ssl_context.wrap_socket(request, server_side=True)
        try:
            conn.settimeout(None)
            self.RequestHandlerClass(conn, client_address, self)
        finally:
            try:
                conn.close()
            except OSError:
                pass


# ---------------------------------------------------------------- start
def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # tidak mengirim data, hanya memilih antarmuka
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return None


# ---- pembuat sertifikat HTTPS tanpa openssl (RSA 2048 + X.509 dibuat sendiri)
def _is_prime(n):
    if n < 2:
        return False
    for sp in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % sp == 0:
            return n == sp
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(32):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits):
    while True:
        c = secrets.randbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_prime(c):
            return c


def _der(tag, body):
    n = len(body)
    if n < 128:
        ln = bytes([n])
    else:
        lb = n.to_bytes((n.bit_length() + 7) // 8, "big")
        ln = bytes([0x80 | len(lb)]) + lb
    return bytes([tag]) + ln + body


def _der_int(n):
    b = n.to_bytes(max(1, (n.bit_length() + 8) // 8), "big")
    return _der(0x02, b)


def _der_oid(dotted):
    parts = [int(x) for x in dotted.split(".")]
    out = bytearray([parts[0] * 40 + parts[1]])
    for v in parts[2:]:
        chunk = [v & 0x7F]
        v >>= 7
        while v:
            chunk.append(0x80 | (v & 0x7F))
            v >>= 7
        out.extend(reversed(chunk))
    return _der(0x06, bytes(out))


def _pem(label, der):
    import base64
    b = base64.b64encode(der).decode()
    return "-----BEGIN %s-----\n%s\n-----END %s-----\n" % (label, "\n".join(b[i:i + 64] for i in range(0, len(b), 64)), label)


def make_self_signed(ips, crt_path, key_path, days=3650):
    p = _gen_prime(1024)
    q = _gen_prime(1024)
    while q == p:
        q = _gen_prime(1024)
    e = 65537
    phi = (p - 1) * (q - 1)
    while phi % e == 0:
        p = _gen_prime(1024)
        phi = (p - 1) * (q - 1)
    n = p * q
    d = pow(e, -1, phi)
    seq = lambda *parts: _der(0x30, b"".join(parts))
    rsa_priv = seq(_der_int(0), _der_int(n), _der_int(e), _der_int(d), _der_int(p), _der_int(q),
                   _der_int(d % (p - 1)), _der_int(d % (q - 1)), _der_int(pow(q, -1, p)))
    null = b"\x05\x00"
    alg_sha256_rsa = seq(_der_oid("1.2.840.113549.1.1.11"), null)
    name = seq(_der(0x31, seq(_der_oid("2.5.4.3"), _der(0x0C, b"Kasir Toko"))))
    now = datetime.datetime.utcnow().replace(microsecond=0)
    fmt = lambda dt: _der(0x17, dt.strftime("%y%m%d%H%M%SZ").encode())
    validity = seq(fmt(now - datetime.timedelta(days=1)), fmt(now + datetime.timedelta(days=days)))
    spki = seq(seq(_der_oid("1.2.840.113549.1.1.1"), null), _der(0x03, b"\x00" + seq(_der_int(n), _der_int(e))))
    names = _der(0x82, b"localhost")
    for ip in ips:
        try:
            names += _der(0x87, bytes(int(x) for x in ip.split(".")))
        except ValueError:
            pass
    ext_san = seq(_der_oid("2.5.29.17"), _der(0x04, seq(names)))
    ext_bc = seq(_der_oid("2.5.29.19"), _der(0x04, seq()))
    ext_eku = seq(_der_oid("2.5.29.37"), _der(0x04, seq(_der_oid("1.3.6.1.5.5.7.3.1"))))
    exts = _der(0xA3, seq(ext_san, ext_bc, ext_eku))
    serial = secrets.randbits(63) | 1
    tbs = seq(_der(0xA0, _der_int(2)), _der_int(serial), alg_sha256_rsa, name, validity, name, spki, exts)
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(tbs).digest()
    k = (n.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (k - len(digest_info) - 3) + b"\x00" + digest_info
    sig = pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")
    cert = seq(tbs, alg_sha256_rsa, _der(0x03, b"\x00" + sig))
    with open(key_path, "w") as f:
        f.write(_pem("RSA PRIVATE KEY", rsa_priv))
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    with open(crt_path, "w") as f:
        f.write(_pem("CERTIFICATE", cert))


def ensure_cert(ip):
    """Mengembalikan (file_sertifikat, file_kunci) atau None.
    Sertifikat sendiri (self-signed) dibuat khusus untuk komputer ini: lewat openssl
    bila ada, jika tidak dengan pembuat bawaan (Python murni). Kunci tidak pernah
    dibagikan antar pemasangan."""
    crt = os.path.join(CERT_DIR, "kasir.crt")
    key = os.path.join(CERT_DIR, "kasir.key")
    tag = os.path.join(CERT_DIR, "ip.txt")
    want = ip or ""
    try:
        have = open(tag, encoding="utf-8").read().strip() if os.path.exists(tag) else None
    except OSError:
        have = None
    if os.path.exists(crt) and os.path.exists(key) and have == want:
        return crt, key
    try:
        os.makedirs(CERT_DIR, exist_ok=True)
    except OSError:
        return None
    try:
        san = "DNS:localhost,IP:127.0.0.1" + ((",IP:" + ip) if ip else "")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650",
             "-keyout", key, "-out", crt, "-subj", "/CN=Kasir Toko", "-addext", "subjectAltName=" + san],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except Exception:
        try:
            make_self_signed(["127.0.0.1"] + ([ip] if ip else []), crt, key)
        except Exception:
            traceback.print_exc()
            return None
    try:
        with open(tag, "w", encoding="utf-8") as f:
            f.write(want)
    except OSError:
        pass
    return crt, key


def start_https(host, ip, port0):
    """Menyalakan server HTTPS di port lain (database sama). Gagal = diam-diam
    dilewati; kasir tetap jalan lewat http biasa."""
    if os.environ.get("KASIR_HTTPS", "1") == "0":
        return None
    pair = ensure_cert(ip)
    if not pair:
        return None
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(pair[0], pair[1])
    except Exception:
        return None
    start = int(os.environ.get("KASIR_HTTPS_PORT", "8443"))
    for port in range(start, start + 20):
        if port == port0:
            continue
        try:
            srv = TLSServer((host, port), Handler)
        except OSError:
            continue
        srv.ssl_context = ctx
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        HTTPS_INFO["httpsPort"] = port
        return srv, port
    return None


RUNTIME = {}


def already_running(port):
    """True bila aplikasi ini sudah berjalan di port tsb (mencegah dua server kembar)."""
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:%d/api/info" % port, timeout=2) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "kasir-toko"
    except Exception:
        return False


def redirect_to_log():
    """Tanpa jendela (pythonw / dijalankan otomatis) tidak ada layar untuk print; arahkan ke data/server.log."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        path = os.path.join(DATA_DIR, "server.log")
        if os.path.exists(path) and os.path.getsize(path) > 1024 * 1024:
            os.replace(path, path + ".lama")
        f = open(path, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    except Exception:
        pass


def write_address_file(port, ip, tls):
    lines = ["Alamat Kasir Toko (diperbarui tiap aplikasi dijalankan)", "",
             "Di komputer ini : http://localhost:%d" % port]
    if ip:
        lines.append("Dari HP / tablet: http://%s:%d   (harus satu Wi-Fi)" % (ip, port))
        if tls:
            lines.append("HP + kamera scan: https://%s:%d   (pilih Lanjutkan saat muncul peringatan)" % (ip, tls[1]))
    try:
        with open(os.path.join(DATA_DIR, "alamat-akses.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass


def reset_owner_pin():
    """Lupa PIN pemilik? Jalankan:  python server.py --reset-pin
    (hanya bisa dilakukan langsung di komputer kasir)."""
    init_db()
    conn = db()
    owners = conn.execute("SELECT * FROM users WHERE role='owner' ORDER BY id").fetchall()
    print("=" * 60)
    print("  ATUR ULANG PIN PEMILIK")
    print("=" * 60)
    if owners:
        target = owners[0]
        if len(owners) > 1:
            for i, o in enumerate(owners, 1):
                print("  %d. %s%s" % (i, o["name"], "" if o["active"] else " (nonaktif)"))
            try:
                target = owners[int(input("  Pilih nomor pemilik: ").strip()) - 1]
            except Exception:
                print("  Pilihan tidak valid.")
                return
        print("  Pemilik: %s" % target["name"])
    else:
        target = None
        print("  Belum ada akun pemilik. Akun baru akan dibuat.")
    try:
        pin = clean_pin(input("  PIN baru (4-9 angka): "))
        if input("  Ulangi PIN baru       : ").strip() != pin:
            print("  PIN tidak sama. Dibatalkan.")
            return
    except ApiError as e:
        print("  " + e.msg)
        return
    conn.execute("BEGIN IMMEDIATE")
    if target:
        set_user_pin(conn, target["id"], pin)
        conn.execute("UPDATE users SET active=1 WHERE id=?", (target["id"],))
    else:
        make_user(conn, "Pemilik", "owner", pin)
    conn.execute("COMMIT")
    print("  Selesai. Jalankan aplikasi seperti biasa lalu masuk dengan PIN baru.")


def main():
    if "--reset-pin" in sys.argv:
        reset_owner_pin()
        return
    background = "--background" in sys.argv
    if sys.stdout is None or sys.stderr is None:
        redirect_to_log()
    port_start = int(os.environ.get("KASIR_PORT", "8000"))
    if already_running(port_start):
        print("Kasir Toko sudah berjalan di http://localhost:%d" % port_start)
        if not background and "--no-browser" not in sys.argv:
            webbrowser.open("http://localhost:%d" % port_start)
        return
    init_db()
    auto_backup()
    threading.Thread(target=ext_loop, daemon=True).start()
    threading.Thread(target=daily_loop, daemon=True).start()
    c0 = db()
    try:
        st0 = get_settings(c0)
    finally:
        c0.close()
    LAN["https_only"] = st0.get("lanHttpsOnly") == "1"
    # KASIR_HOST (mis. dari aplikasi Android) menang; selain itu ikut pengaturan "Akses dari HP"
    host = os.environ.get("KASIR_HOST") or ("0.0.0.0" if st0.get("lanAccess") == "1" else "127.0.0.1")
    port0 = int(os.environ.get("KASIR_PORT", "8000"))
    httpd = None
    for port in range(port0, port0 + 20):
        try:
            httpd = QuietHTTPServer((host, port), Handler)
            break
        except OSError:
            continue
    if not httpd:
        print("Tidak bisa membuka port. Tutup aplikasi lain lalu coba lagi.")
        sys.exit(1)
    ip = lan_ip()
    tls = start_https(host, ip if host == "0.0.0.0" else None, port)
    RUNTIME.update({"port": port, "ip": ip if host == "0.0.0.0" else None})
    write_address_file(port, RUNTIME["ip"], tls)
    print("=" * 60)
    print("  KASIR TOKO sedang berjalan")
    print("  Buka di komputer ini : http://localhost:%d" % port)
    if ip and host == "0.0.0.0":
        print("  Buka dari HP/tablet  : http://%s:%d  (harus satu Wi-Fi)" % (ip, port))
        if tls:
            print("  HP + KAMERA SCAN     : https://%s:%d  (peringatan keamanan: pilih Lanjutkan/Advanced)" % (ip, tls[1]))
    print("  Database             : %s" % DB_PATH)
    print("  Tutup jendela ini untuk menghentikan aplikasi.")
    print("=" * 60)
    if "--no-browser" not in sys.argv and not background:
        threading.Timer(1.0, lambda: webbrowser.open("http://localhost:%d" % port)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if tls:
            tls[0].shutdown()


if __name__ == "__main__":
    main()
