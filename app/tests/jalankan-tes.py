"""Menjalankan tes API Kasir Toko pada salinan sementara aplikasi (data toko asli TIDAK disentuh).

Pakai:  python tests/jalankan-tes.py
Tiap tes memakai server baru dengan database kosong di folder sementara.
"""
import os, re, shutil, socket, subprocess, sys, tempfile, time

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TES = os.path.join(AKAR, "tests")
DAFTAR = ["t_biz_api", "t_buku_api", "t_qris_api", "t_laci_api", "t_nota_api", "t_tahap1", "t_tahap3", "t_v1205", "t_transfer", "t_audit"]
BUTUH_LAN = {"t_v1205"}   # tes ini juga mengakses lewat alamat IP komputer


def port_bebas():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def tunggu(port, detik=25):
    for _ in range(detik * 5):
        try:
            socket.create_connection(("127.0.0.1", port), 0.3).close(); return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    gagal = []
    for nama in DAFTAR:
        tmp = tempfile.mkdtemp(prefix="kasir-tes-")
        app = os.path.join(tmp, "app")
        shutil.copytree(AKAR, app, ignore=shutil.ignore_patterns("data", "__pycache__", "tests", "*.zip"))
        port = port_bebas()
        teks = open(os.path.join(TES, nama + ".py"), encoding="utf-8").read()
        teks = re.sub(r"http://(127\.0\.0\.1|localhost):\d+", "http://127.0.0.1:%d" % port, teks)
        teks = re.sub(r"/tmp/appt\d?/data|/tmp/uxrev/data", os.path.join(app, "data").replace("\\", "/"), teks)
        berkas = os.path.join(tmp, nama + ".py")
        open(berkas, "w", encoding="utf-8").write(teks)
        env = dict(os.environ, KASIR_PORT=str(port), KASIR_HTTPS="0", KASIR_HOST="0.0.0.0" if nama in BUTUH_LAN else "127.0.0.1")
        srv = subprocess.Popen([sys.executable, "server.py", "--no-browser"], cwd=app, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if not tunggu(port):
                print("GAGAL  %-12s server tidak mau jalan" % nama); gagal.append(nama); continue
            args = [str(port), "127.0.0.1"] if nama in BUTUH_LAN else []
            r = subprocess.run([sys.executable, berkas] + args, cwd=tmp, capture_output=True, text=True, timeout=300, env=dict(os.environ, PYTHONPATH=app))
            akhir = (r.stdout.strip().splitlines() or ["(tanpa keluaran)"])[-1]
            bad = ("FAIL" in r.stdout) or r.returncode != 0
            print("%s  %-12s %s" % ("GAGAL" if bad else "LULUS", nama, akhir))
            if bad:
                gagal.append(nama); print(r.stdout[-1500:], r.stderr[-800:])
        finally:
            srv.terminate()
            try: srv.wait(5)
            except Exception: srv.kill()
            shutil.rmtree(tmp, ignore_errors=True)
    print("\nSEMUA LULUS" if not gagal else "\nGAGAL: " + ", ".join(gagal))
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(main())
