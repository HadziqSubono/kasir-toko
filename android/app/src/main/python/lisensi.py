"""Pemeriksa lisensi Kasir Toko (hanya memverifikasi; kunci privat ada pada penerbit)."""
import base64
import datetime
import hashlib
import json
import secrets

PUBLIC_N = "adf8e22b1db4be16a690f722e8ad1fc46d2e2979a0df12c0d1648889223c4ba093289d1b410a7940742a0ee83ddd890026770c3ba9124be9ef42ecec40180f65ad575425eea9bba65679c32f429ed6a552b36b9eec6045f8cd3610fd6345ee4d4ef7749b760561b7e3331362382a877880ee0389007360466a3a5dad82081b079b7534ede69e7e9b6e88e335d762fefaf99c90f29e7c6b23e9a2bd4b960c497337087de60e310c6a1405c14f870cb44081c4cf816669cc3bc9759731656d845e90ac14c0d0820c77a40a3b7398332e00c6b5d5cfa2bb4ee0ef6960dfae5a0738cefc867ce5bc22a547f9be5f836af6ab53dfadddfc758e1dcf5229416e1d9de1"
PUBLIC_E = 65537
TRIAL_DAYS = 30
_DIGEST_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_install_id():
    g = lambda: "".join(secrets.choice(_ALPHA) for _ in range(4))
    return "KT-%s-%s-%s" % (g(), g(), g())


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _open(key):
    """Periksa tanda tangan; kembalikan payload (dict) atau None."""
    try:
        tag, body_b, sig_b = "".join(str(key).split()).split(".")
        if tag != "KT1":
            return None
        body, sig = _unb64(body_b), _unb64(sig_b)
        n = int(PUBLIC_N, 16)
        klen = (n.bit_length() + 7) // 8
        if len(sig) != klen:
            return None
        em = pow(int.from_bytes(sig, "big"), PUBLIC_E, n).to_bytes(klen, "big")
        di = _DIGEST_PREFIX + hashlib.sha256(body).digest()
        want = b"\x00\x01" + b"\xff" * (klen - len(di) - 3) + b"\x00" + di
        if em != want:
            return None
        p = json.loads(body.decode("utf-8"))
        return p if isinstance(p, dict) else None
    except Exception:
        return None


def verify(key, install_id, today=None):
    """Kunci lisensi: (payload, None) bila sah, atau (None, pesan_kesalahan)."""
    p = _open(key)
    if not p or p.get("t"):
        return None, "Kunci lisensi tidak valid. Salin ulang seluruhnya dari pesan penerbit."
    if p.get("id") != install_id:
        return None, "Kunci ini untuk pemasangan lain (ID %s). Kirim ID pemasangan ini ke penerbit." % p.get("id", "?")
    end = p.get("berakhir")
    if end and (today or datetime.date.today()).isoformat() > end:
        return None, "Lisensi ini sudah berakhir pada %s." % end
    return p, None


def verify_reset(key, install_id, nonce, today=None):
    """Kunci reset PIN dari penerbit: terikat ID pemasangan + kode permintaan, berlaku singkat."""
    p = _open(key)
    if not p or p.get("t") != "reset":
        return "Kunci reset tidak valid. Salin ulang seluruhnya dari pesan penerbit."
    if p.get("id") != install_id or not nonce or p.get("n") != nonce:
        return "Kunci reset ini bukan untuk permintaan yang sedang aktif. Buat kode permintaan baru."
    if (today or datetime.date.today()).isoformat() > p.get("exp", ""):
        return "Kunci reset sudah kedaluwarsa. Minta kunci baru ke penerbit."
    return None


def new_nonce():
    return "".join(secrets.choice(_ALPHA) for _ in range(8))
