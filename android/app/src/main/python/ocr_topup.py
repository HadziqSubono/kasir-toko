# -*- coding: utf-8 -*-
"""
Baca screenshot transaksi (top up e-wallet, pulsa HP, token listrik) lalu isi
data otomatis untuk menu Layanan di kasir.

Pembacaan gambar memakai RapidOCR (sama seperti aplikasi cetak token Anda):
    pip install rapidocr-onnxruntime pillow numpy
Bagian ini OPSIONAL. Jika pustaka tidak terpasang, kasir tetap berjalan normal
dan hanya tombol baca screenshot yang menampilkan pesan cara memasangnya.

Jika file parser_token.py (dari aplikasi cetak token) diletakkan di folder yang
sama, parser itu dipakai untuk screenshot token listrik.
"""
import io
import os
import re
import sys
import threading

BASE = os.path.dirname(os.path.abspath(__file__))
MAX_SIDE = 2200

_engine = None
_lock = threading.Lock()


class OcrUnavailable(Exception):
    pass


# ---------------------------------------------------------------- mesin OCR
def _load_engine():
    global _engine
    if _engine is not None:
        return _engine
    try:
        from rapidocr_onnxruntime import RapidOCR
        _engine = ("old", RapidOCR())
    except ImportError:
        try:
            from rapidocr import RapidOCR
            _engine = ("new", RapidOCR())
        except ImportError:
            raise OcrUnavailable(
                "Pembaca gambar (OCR) belum terpasang di komputer kasir. Jalankan di Command Prompt: "
                "pip install rapidocr-onnxruntime pillow numpy  (butuh internet sekali saja), lalu jalankan ulang aplikasi."
            )
    return _engine


def run_ocr(image_bytes):
    """Kembalikan daftar (box, teks, skor) dari gambar."""
    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        raise OcrUnavailable("Pustaka Pillow/numpy belum terpasang. Jalankan: pip install pillow numpy rapidocr-onnxruntime")
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        raise ValueError("Gambar tidak bisa dibuka")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    kind, eng = _load_engine()
    arr = np.array(img)
    with _lock:
        if kind == "old":
            result, _ = eng(arr)
            return [(r[0], r[1], r[2] if len(r) > 2 else 1.0) for r in (result or [])]
        out = eng(arr)
        if getattr(out, "txts", None) is None:
            return []
        return list(zip(out.boxes, out.txts, out.scores))


def items_to_lines(items):
    """Susun hasil OCR menjadi baris teks (kiri ke kanan, atas ke bawah)."""
    boxes = []
    for box, text, *_ in items:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append((sum(ys) / len(ys), min(xs), max(ys) - min(ys), str(text)))
    if not boxes:
        return []
    boxes.sort(key=lambda b: (b[0], b[1]))
    hs = sorted(b[2] for b in boxes)
    med = hs[len(hs) // 2] or 10
    rows, cur = [], [boxes[0]]
    for b in boxes[1:]:
        mean_y = sum(c[0] for c in cur) / len(cur)
        if abs(b[0] - mean_y) < 0.6 * med:
            cur.append(b)
        else:
            rows.append(cur)
            cur = [b]
    rows.append(cur)
    return [" ".join(c[3] for c in sorted(r, key=lambda c: c[1])).strip() for r in rows if r]


# ---------------------------------------------------------------- pembaca teks
EWALLETS = [
    ("DANA", r"\bdana\b"),
    ("GoPay", r"go\s*-?\s*pay|\bgopay\b"),
    ("ShopeePay", r"shopee\s*-?\s*pay|\bspay\b"),
    ("OVO", r"\bovo\b"),
    ("LinkAja", r"link\s*-?\s*aja"),
]
PULSA_OPS = [
    ("Telkomsel", r"telkomsel|simpati|kartu\s*as\b|\bhalo\b"),
    ("Indosat", r"indosat|\bim3\b|ooredoo|mentari"),
    ("XL", r"\bxl\b|axiata|\baxis\b"),
    ("Tri", r"\btri\b|\bthree\b|\b3\s*\(three\)"),
    ("Smartfren", r"smartfren"),
    ("by.U", r"\bby\.?\s?u\b"),
]
TOKEN_HINT = r"\bpln\b|token\s*listrik|listrik\s*prabayar|prabayar|\bkwh\b|no\.?\s*meter|nomor\s*meter|id\s*pel|idpel|stroom"
PULSA_HINT = r"\bpulsa\b|paket\s*data|isi\s*ulang\s*pulsa"
EWALLET_HINT = r"top\s*-?\s*up|topup|isi\s*saldo|saldo"

PHONE_RE = re.compile(r"(?<!\d)(?:\+?62|0)8\d{8,12}(?!\d)")
LONGNUM_RE = re.compile(r"(?<!\d)\d{10,13}(?!\d)")
AMT_RE = re.compile(r"(?<![\d.,])(?P<rp>rp\.?\s*)?(?P<num>\d{1,3}(?:[.,]\d{3})+|\d{4,9})(?:[.,]\d{1,2})?(?!\d)", re.I)

LBL_ADMIN = re.compile(r"admin|biaya|fee|layanan|service|ppn|materai", re.I)
LBL_TOTAL = re.compile(r"total|bayar|dibayar|pembayaran|tagihan", re.I)
LBL_NOMINAL = re.compile(r"nominal|denom|top\s*-?\s*up|topup|isi|pulsa|token|paket", re.I)
LBL_NOMINAL_WEAK = re.compile(r"harga|jumlah|nilai|pembelian|beli|amount|saldo", re.I)
_ANY_PROVIDER = [rx for _, rx in EWALLETS + PULSA_OPS]
LBL_PHONE = re.compile(r"tujuan|nomor|no\.?\s*hp|\bhp\b|telepon|telp|akun|penerima|pelanggan|ponsel", re.I)
LBL_METER = re.compile(r"meter|id\s*pel|idpel|pelanggan", re.I)


def _squash(s):
    """Hapus spasi/strip di antara angka (OCR sering memecah nomor)."""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"(?<=\d)[ \-](?=\d)", "", s)
    return s


def _norm_phone(p):
    d = re.sub(r"\D", "", p)
    if d.startswith("62"):
        d = "0" + d[2:]
    return d


def _amounts(line):
    out = []
    for m in AMT_RE.finditer(line):
        num = m.group("num")
        if not m.group("rp") and not re.search(r"[.,]", num):
            continue
        v = int(re.sub(r"\D", "", num))
        if 1000 <= v <= 9999999:
            out.append(v)
    return out


def _first_match(text, pairs):
    best = None
    for name, rx in pairs:
        m = re.search(rx, text, re.I)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    return best[1] if best else ""


def parse_lines(lines):
    text = "\n".join(lines)
    notes = []

    # ---- jenis layanan
    score = {"token": 0, "pulsa": 0, "ewallet": 0}
    if re.search(TOKEN_HINT, text, re.I):
        score["token"] += 3
    if re.search(PULSA_HINT, text, re.I):
        score["pulsa"] += 2
    if _first_match(text, PULSA_OPS):
        score["pulsa"] += 1
    if re.search(EWALLET_HINT, text, re.I):
        score["ewallet"] += 2
    if _first_match(text, EWALLETS):
        score["ewallet"] += 1
    best = max(score.values())
    kind = None
    if best > 0:
        kind = [k for k in ("token", "pulsa", "ewallet") if score[k] == best][0]
        if list(score.values()).count(best) > 1:
            notes.append("Jenis layanan kurang jelas, periksa kembali.")

    provider = ""
    if kind == "ewallet":
        provider = _first_match(text, EWALLETS)
    elif kind == "pulsa":
        provider = _first_match(text, PULSA_OPS)
    elif kind == "token":
        provider = "PLN"

    # ---- nomor tujuan
    target = ""
    squashed = [_squash(l) for l in lines]
    if kind == "token":
        cands = []
        for i, l in enumerate(squashed):
            for m in LONGNUM_RE.finditer(l):
                labeled = bool(LBL_METER.search(lines[i])) or (i > 0 and bool(LBL_METER.search(lines[i - 1])) and not LONGNUM_RE.search(squashed[i - 1]))
                is_phone = bool(PHONE_RE.fullmatch(m.group(0)))
                cands.append((labeled, is_phone, m.group(0)))
        pick = next((c for c in cands if c[0]), None) or next((c for c in cands if not c[1]), None)
        if pick:
            target = pick[2]
    else:
        cands = []
        for i, l in enumerate(squashed):
            for m in PHONE_RE.finditer(l):
                labeled = bool(LBL_PHONE.search(lines[i])) or (i > 0 and bool(LBL_PHONE.search(lines[i - 1])) and not PHONE_RE.search(squashed[i - 1]))
                cands.append((labeled, _norm_phone(m.group(0))))
        pick = next((c for c in cands if c[0]), None) or (cands[0] if cands else None)
        if pick:
            target = pick[1]
            if len({c[1] for c in cands}) > 1:
                notes.append("Ada lebih dari satu nomor di gambar, periksa nomor tujuan.")

    # ---- nominal
    nominal_c, weak_c, total_c, admin_c, any_c, stroom_c, tax_c = [], [], [], [], [], [], []
    for i, l in enumerate(lines):
        amts = _amounts(l)
        label = l
        if not amts and i + 1 < len(lines) and not re.search(r"[A-Za-z]{3,}", re.sub(r"\brp\b", "", lines[i + 1], flags=re.I)):
            amts = _amounts(lines[i + 1])
        if not amts:
            continue
        is_admin, is_total, is_nom = bool(LBL_ADMIN.search(label)), bool(LBL_TOTAL.search(label)), bool(LBL_NOMINAL.search(label))
        v = amts[0]
        any_c.append(v)
        if kind == "token" and re.search(r"stroom", label, re.I) and not is_admin:
            stroom_c.append(v)  # RP STROOM/TOKEN: belum termasuk pajak, bukan harga token
        elif kind == "token" and re.search(r"pbjt|ppn|meterai|angsuran", label, re.I):
            tax_c.append(v)
        elif is_admin:
            admin_c.append(v)
        elif is_total:
            total_c.append(v)
        elif is_nom or any(re.search(rx, label, re.I) for rx in _ANY_PROVIDER):
            nominal_c.append(v)
        elif LBL_NOMINAL_WEAK.search(label):
            weak_c.append(v)
    amount = 0
    if nominal_c:
        amount = nominal_c[0]
    elif weak_c and not (kind == "token" and total_c and admin_c):
        amount = weak_c[0]
    elif total_c and admin_c and total_c[0] - admin_c[0] >= 1000:
        amount = total_c[0] - admin_c[0]
        if kind != "token":
            notes.append("Nominal dihitung dari total dikurangi biaya admin.")
    elif kind == "token" and stroom_c:
        amount = stroom_c[0] + sum(tax_c)
        notes.append("Harga token dihitung dari stroom + pajak, periksa kembali.")
    elif total_c:
        amount = total_c[0]
        notes.append("Nominal diambil dari total, periksa kembali.")
    elif any_c:
        amount = any_c[0]
        notes.append("Nominal ditebak dari angka pertama, periksa kembali.")

    # Token listrik: "BIAYA ADMIN PAYMENT CHANNEL" dibayar toko ke PLN (bagian dari RP BAYAR), bukan dari pembeli
    channel = admin_c[0] if (kind == "token" and admin_c) else 0
    res = {"type": kind, "provider": provider, "target": target, "amount": amount, "channel": channel, "notes": notes, "lines": lines}
    _extra(lines, res)
    return res


_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7, "agu": 8, "aug": 8, "agt": 8,
           "sep": 9, "okt": 10, "oct": 10, "nov": 11, "des": 12, "dec": 12}
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\s+(jan|feb|mar|apr|mei|may|jun|jul|agu|agt|aug|sep|okt|oct|nov|des|dec)[a-z]*\.?\s+(\d{4})", re.I)
DATE_NUM_RE = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)")
LBL_RECV_NAME = re.compile(r"(?:receiver|recipient)\s*name|nama\s*(?:penerima|tujuan)|penerima", re.I)
LBL_RECV_ACC = re.compile(r"(?:dana|gopay|ovo|shopeepay|linkaja)?\s*(?:account|akun)\b|no\.?\s*(?:hp|akun|rekening)|nomor\s*(?:hp|akun)", re.I)
SEND_RE = re.compile(r"(?:send\s*money|kirim\s*uang|transfer)[^\n]*?\brp\.?\s*(\d[\d.,]*)\s*(?:to|ke|kepada)\s+(.+)$", re.I)


def _clean_name(n):
    n = re.sub(r"[^\w .'\-]", " ", n, flags=re.U)
    n = re.sub(r"\s+", " ", n).strip(" .-'")
    if len(n) < 2 or re.fullmatch(r"[\d ]+", n):
        return ""
    return n[:60]


def _extra(lines, res):
    """Data tambahan untuk Buku pulsa & token: nama penerima, tanggal, dan khusus bukti kirim uang e-wallet
    (nomor 'DANA Account' penerima dipakai sebagai tujuan, bukan 'DANA ID' pengirim yang disamarkan)."""
    notes = res["notes"]
    name = ""
    # Send Money Rp45.000 to NAMA
    for l in lines:
        m = SEND_RE.search(l)
        if m:
            name = _clean_name(m.group(2))
            v = int(re.sub(r"\D", "", m.group(1)) or 0)
            if v >= 1000 and res["type"] in (None, "ewallet"):
                res["amount"] = v
                notes[:] = [n for n in notes if not n.startswith("Nominal")]
                if res["type"] is None:
                    res["type"] = "ewallet"
            break
    # Receiver Name NAMA (satu baris atau baris berikutnya)
    for i, l in enumerate(lines):
        m = LBL_RECV_NAME.search(l)
        if m:
            rest = l[m.end():].strip(" :-")
            if not rest and i + 1 < len(lines):
                rest = lines[i + 1]
            n = _clean_name(rest)
            if n:
                name = n
                break
    # nomor akun penerima
    acc = ""
    for i, l in enumerate(lines):
        if re.search(r"\bid\b", l, re.I) and re.search(r"[•*xX]{2,}|\u2022", l):
            continue  # DANA ID pengirim yang disamarkan
        m = re.search(r"(?:account|akun)\b", l, re.I)
        if m and not re.search(r"[•*]{2,}", l):
            cand = _squash(l[m.end():]) or ""
            mm = PHONE_RE.search(cand) or (PHONE_RE.search(_squash(lines[i + 1])) if i + 1 < len(lines) else None)
            if mm:
                acc = _norm_phone(mm.group(0))
                break
    if acc and res["type"] in (None, "ewallet"):
        res["target"] = acc
        notes[:] = [n for n in notes if "lebih dari satu nomor" not in n]
    elif res["target"]:
        # tanpa label "Account/Akun": nomor yang terambil bisa jadi ID pengirim (mis. "DANA ID 0822...")
        tdig = res["target"]
        def has_t(l):
            return tdig in _squash(l) or (tdig.startswith("0") and ("62" + tdig[1:]) in _squash(l))
        on_id = any(has_t(l) and re.search(r"\bid\b", l, re.I) for l in lines)
        labeled = any(has_t(l) and (LBL_PHONE.search(l) or (i > 0 and LBL_PHONE.search(lines[i - 1]))) for i, l in enumerate(lines))
        if on_id and not labeled:
            others = [m for l in lines if not re.search(r"\bid\b", l, re.I) for m in (PHONE_RE.findall(_squash(l)))]
            others = [_norm_phone(m) for m in others]
            if others:
                res["target"] = others[0]
                notes.append("Nomor pertama di gambar adalah ID pengirim; dipakai nomor lain. Periksa nomor tujuan.")
            else:
                res["target"] = ""
                notes.append("Nomor di gambar adalah ID pengirim (bukan tujuan), jadi dikosongkan. Isi nomor tujuan manual.")
        elif not labeled:
            notes.append("Nomor tujuan tidak berlabel di gambar, periksa dulu.")
    if name:
        res["name"] = name
    else:
        res["name"] = ""
    # tanggal
    res["date"] = ""
    text = "\n".join(lines)
    m = DATE_RE.search(text)
    try:
        import datetime
        if m:
            d = datetime.date(int(m.group(3)), _MONTHS[m.group(2).lower()[:3]], int(m.group(1)))
            res["date"] = d.isoformat()
        else:
            m = DATE_NUM_RE.search(text)
            if m:
                d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                res["date"] = d.isoformat()
    except (ValueError, KeyError):
        res["date"] = ""


def _user_token_parser(items, result):
    """Pakai parser_token.py milik aplikasi cetak token (jika ada di folder ini)."""
    if not os.path.exists(os.path.join(BASE, "parser_token.py")):
        return
    try:
        if BASE not in sys.path:
            sys.path.insert(0, BASE)
        import parser_token as pt
        d = pt.parse(pt.ocr_to_rows(items))
        meter = re.sub(r"\D", "", str(d.get("meter", "")))
        harga = pt._rp_int(d.get("harga", ""))
        if len(meter) >= 6:
            result["target"] = meter
        if harga and harga >= 1000:
            result["amount"] = int(harga)
        result["provider"] = "PLN"
        result["notes"].insert(0, "Token listrik dibaca dengan parser_token.")
    except Exception:
        pass


def read_screenshot(image_bytes):
    items = run_ocr(image_bytes)
    result = parse_lines(items_to_lines(items))
    if result["type"] == "token":
        _user_token_parser(items, result)
    if not result["lines"]:
        result["notes"].append("Tidak ada teks yang terbaca dari gambar.")
    return result
