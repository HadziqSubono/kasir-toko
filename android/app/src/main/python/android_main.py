"""Penjalan server Kasir Toko di dalam aplikasi Android (dipanggil dari MainActivity.kt)."""
import os
import sys

_port = [None]


def start(files_dir, host="127.0.0.1", port=8000):
    import server

    data = os.path.join(files_dir, "data")
    server.DATA_DIR = data
    server.BACKUP_DIR = os.path.join(data, "cadangan")
    server.DB_PATH = os.path.join(data, "toko.db")
    server.CERT_DIR = os.path.join(data, "sertifikat")
    server.INDEX_PATH = os.path.join(files_dir, "index.html")   # disalin dari assets oleh MainActivity
    server.SEED_PATH = os.path.join(files_dir, "seed.json")
    os.environ["KASIR_HTTPS"] = "0"        # HTTPS tidak perlu: WebView memakai http://localhost (aman untuk kamera)
    os.environ["KASIR_HOST"] = host        # 127.0.0.1 = hanya aplikasi ini; 0.0.0.0 = HP lain boleh ikut (satu Wi-Fi)
    os.environ["KASIR_PORT"] = str(port)
    sys.argv = ["server.py", "--no-browser"]
    server.main()


def port():
    try:
        import server
        return server.RUNTIME.get("port")
    except Exception:
        return None
