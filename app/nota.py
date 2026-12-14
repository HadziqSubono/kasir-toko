# -*- coding: utf-8 -*-
"""
Rekap nota pembelian: baca/tulis Excel (.xlsx) tanpa pustaka tambahan, dan tebak isi nota dari
hasil pembacaan gambar (OCR). Semua hanya memakai pustaka bawaan Python.
"""
import io
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
MAX_XLSX = 8 * 1024 * 1024
MAX_UNZIPPED = 40 * 1024 * 1024
MAX_ROWS = 600


class NotaError(Exception):
    pass


# ------------------------------------------------------------------ angka
def parse_number(s):
    """'90.000' -> 90000, '1.250,50' -> 1250.5, 'Rp 12,000' -> 12000. None bila bukan angka."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = re.sub(r"(?i)^\s*rp\.?\s*", "", str(s)).strip()
    t = t.replace(" ", "")
    if not t or not re.fullmatch(r"[0-9.,]+", t):
        return None
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        return float(re.sub(r"[.,]", "", t))
    if re.fullmatch(r"\d+[.,]\d{1,2}", t):
        return float(t.replace(",", "."))
    if re.fullmatch(r"\d+", t):
        return float(t)
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", t):
        return float(t.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", t):
        return float(t.replace(",", ""))
    return None


def safe_eval(expr):
    """Hitung rumus sederhana seperti 12*6, 90000/100, (4*12)+2. None bila tidak aman."""
    e = str(expr).strip().lstrip("=").replace(",", ".").replace("x", "*").replace("X", "*").replace("×", "*")
    if not e or len(e) > 60 or not re.fullmatch(r"[0-9.+\-*/() ]+", e):
        return None
    try:
        v = eval(compile(e, "<rumus>", "eval"), {"__builtins__": {}}, {})
    except Exception:
        return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    return None


# ------------------------------------------------------------------ baca xlsx
def _col_index(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    n = 0
    for ch in (m.group(1) if m else "A"):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _xml(z, name):
    data = z.read(name)
    if b"<!DOCTYPE" in data[:2000].upper() or b"<!ENTITY" in data[:4000].upper():
        raise NotaError("Berkas Excel tidak aman dibuka.")
    return ET.fromstring(data)


def _read_sheets(raw):
    if len(raw) > MAX_XLSX:
        raise NotaError("Berkas Excel terlalu besar (maksimal 8 MB).")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise NotaError("Berkas ini bukan Excel (.xlsx). Simpan dulu sebagai .xlsx.")
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise NotaError("Isi berkas Excel terlalu besar.")
    names = set(z.namelist())
    if "xl/workbook.xml" not in names:
        raise NotaError("Berkas ini bukan Excel (.xlsx) yang valid.")
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in _xml(z, "xl/sharedStrings.xml").findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    wb = _xml(z, "xl/workbook.xml")
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for r in _xml(z, "xl/_rels/workbook.xml.rels"):
            rels[r.get("Id")] = r.get("Target")
    out = []
    for sh in wb.find("m:sheets", NS):
        target = rels.get(sh.get("{%s}id" % NS["r"]), "")
        target = target.lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        if path not in names:
            continue
        rows = []
        for row in _xml(z, path).iter("{%s}row" % NS["m"]):
            cells = {}
            for c in row.findall("m:c", NS):
                t = c.get("t")
                v = c.find("m:v", NS)
                f = c.find("m:f", NS)
                val = None
                if t == "s" and v is not None and (v.text or "").isdigit():
                    i = int(v.text)
                    val = shared[i] if i < len(shared) else None
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
                elif t in ("str", "e"):
                    val = v.text if v is not None else None
                elif v is not None and v.text not in (None, ""):
                    try:
                        val = float(v.text)
                    except ValueError:
                        val = v.text
                if val is None and f is not None and f.text:
                    val = safe_eval(f.text)
                cells[_col_index(c.get("r"))] = val
            rows.append(cells)
            if len(rows) > MAX_ROWS:
                break
        out.append((sh.get("name") or "Lembar", rows))
    return out


HEAD = {
    "name": ("nama barang", "nama", "barang", "produk", "nama produk", "item"),
    "qty": ("kuantitas", "qty", "jumlah", "jml", "kuantitas (pcs)"),
    "unit": ("satuan", "sat", "unit"),
    "unit_cost": ("harga satuan", "harga beli", "modal", "harga modal"),
    "total": ("harga total", "total", "jumlah harga", "subtotal harga", "total beli"),
    "sell": ("harga jual",),
    "fix": ("harga fix", "harga jual fix", "harga final"),
}


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def read_xlsx(raw):
    """Kembalikan [{sheet, items:[{name,qty,unit,total,cost,price}], skipped}] dari susunan kolom rekap nota."""
    result = []
    for title, rows in _read_sheets(raw):
        head_i, cols = None, {}
        for i, cells in enumerate(rows[:15]):
            found = {}
            for ci, v in cells.items():
                n = _norm(v)
                for key, alts in HEAD.items():
                    if n in alts and key not in found.values():
                        found[ci] = key
            if "name" in found.values() and ("qty" in found.values() or "total" in found.values()):
                head_i, cols = i, found
                break
        if head_i is None:
            continue
        inv = {}
        for ci, k in cols.items():
            inv.setdefault(k, ci)
        items, skipped = [], 0
        for cells in rows[head_i + 1:]:
            name = str(cells.get(inv["name"]) or "").strip()
            if not name or _norm(name) in ("subtotal", "total", "jumlah"):
                continue
            def num(key):
                v = cells.get(inv[key]) if key in inv else None
                if isinstance(v, (int, float)):
                    return float(v)
                return parse_number(v) if v not in (None, "") else None
            qty, total, ucost = num("qty"), num("total"), num("unit_cost")
            if qty is None and isinstance(cells.get(inv.get("qty", -1)), str):
                qty = safe_eval(cells.get(inv["qty"]))
            if not qty or qty <= 0:
                skipped += 1
                continue
            if total is None and ucost is not None:
                total = ucost * qty
            price = num("fix") or num("sell")
            items.append({
                "name": re.sub(r"\s+", " ", name),
                "qty": int(round(qty)),
                "unit": str(cells.get(inv["unit"]) or "pcs").strip().lower()[:20] if "unit" in inv else "pcs",
                "total": int(round(total)) if total is not None else 0,
                "price": int(round(price)) if price else 0,
            })
        if items:
            result.append({"sheet": title, "items": items, "skipped": skipped})
    if not result:
        raise NotaError("Tidak ada tabel nota yang dikenali. Pastikan baris judul memuat kolom \"Nama Barang\" dan \"Kuantitas\".")
    return result


# ------------------------------------------------------------------ tulis xlsx
def _colname(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet_name(name, used):
    base = re.sub(r"[\[\]:*?/\\]", " ", str(name or "Nota")).strip()[:31] or "Nota"
    n, k = base, 2
    while n.lower() in used:
        suffix = " %d" % k
        n = base[:31 - len(suffix)] + suffix
        k += 1
    used.add(n.lower())
    return n


def write_xlsx(sheets, margin=0.10):
    """sheets = [{name, items:[{name,qty,unit,total,price}]}] -> bytes .xlsx dengan susunan kolom rekap Anda."""
    used = set()
    sheet_xml, names = [], []
    for sh in sheets:
        names.append(_sheet_name(sh.get("name"), used))
        items = sh.get("items") or []
        rows = ['<row r="1">' + "".join(
            '<c r="%s1" t="inlineStr" s="1"><is><t>%s</t></is></c>' % (_colname(i), escape(h))
            for i, h in enumerate(["No", "Nama Barang", "Kuantitas", "Satuan", "Harga Satuan", "Harga Total", "Harga Jual", "Harga fix", "Harga total fix"]))
            + "</row>"]
        sum_f = sum_i = 0
        for n, it in enumerate(items, 1):
            r = n + 1
            qty = int(it.get("qty") or 0)
            total = int(it.get("total") or 0)
            price = int(it.get("price") or 0)
            unitc = total / qty if qty else 0
            ftot = unitc * qty
            jual = unitc * (1 + margin)
            sum_f += ftot
            sum_i += price * qty
            rows.append(
                '<row r="%d">' % r
                + '<c r="A%d"><v>%d</v></c>' % (r, n)
                + '<c r="B%d" t="inlineStr"><is><t>%s</t></is></c>' % (r, escape(str(it.get("name") or "")))
                + '<c r="C%d"><v>%d</v></c>' % (r, qty)
                + '<c r="D%d" t="inlineStr"><is><t>%s</t></is></c>' % (r, escape(str(it.get("unit") or "pcs").upper()))
                + '<c r="E%d" s="2"><f>%d/%d</f><v>%r</v></c>' % (r, total, qty, unitc) if qty else
                '<row r="%d"><c r="A%d"><v>%d</v></c><c r="B%d" t="inlineStr"><is><t>%s</t></is></c><c r="C%d"><v>0</v></c>' % (r, r, n, r, escape(str(it.get("name") or "")), r)
            )
            if qty:
                rows[-1] += (
                    '<c r="F%d" s="2"><f>E%d*C%d</f><v>%r</v></c>' % (r, r, r, ftot)
                    + '<c r="G%d" s="2"><f>E%d*%s</f><v>%r</v></c>' % (r, r, repr(1 + margin), jual)
                    + '<c r="H%d" s="2"><v>%d</v></c>' % (r, price)
                    + '<c r="I%d" s="2"><f>H%d*C%d</f><v>%d</v></c>' % (r, r, r, price * qty)
                )
            rows[-1] += "</row>"
        last = len(items) + 2
        rows.append(
            '<row r="%d"><c r="A%d" t="inlineStr" s="1"><is><t>Subtotal</t></is></c>' % (last, last)
            + '<c r="F%d" s="2"><f>SUM(F2:F%d)</f><v>%r</v></c>' % (last, last - 1, sum_f)
            + '<c r="I%d" s="2"><f>SUM(I2:I%d)</f><v>%d</v></c></row>' % (last, last - 1, sum_i)
        )
        sheet_xml.append(
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="%s"><cols><col min="1" max="1" width="6" customWidth="1"/><col min="2" max="2" width="38" customWidth="1"/>'
            '<col min="3" max="9" width="15" customWidth="1"/></cols><sheetData>%s</sheetData>'
            '<mergeCells count="1"><mergeCell ref="A%d:E%d"/></mergeCells></worksheet>' % (NS["m"], "".join(rows), last, last))
    if not sheet_xml:
        raise NotaError("Tidak ada nota untuk diekspor.")
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
          + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(len(sheet_xml)))
          + '</Types>')
    wbx = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="%s" xmlns:r="%s"><sheets>' % (NS["m"], NS["r"])
           + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n, {'"': "&quot;"}), i + 1, i + 1) for i, n in enumerate(names))
           + '</sheets></workbook>')
    wbrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(sheet_xml)))
              + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(sheet_xml) + 1))
    rootrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="%s">'
              '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0"/></numFmts>'
              '<fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><sz val="11"/><name val="Arial"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
              '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % NS["m"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rootrels)
        z.writestr("xl/workbook.xml", wbx)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/styles.xml", styles)
        for i, x in enumerate(sheet_xml):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), x)
    return buf.getvalue()


# ------------------------------------------------------------------ tebak isi nota dari teks OCR
UNITS = {"pcs", "pc", "bks", "bungkus", "box", "dus", "ktk", "krt", "rtg", "renteng", "ikat", "rak", "lsn", "lusin", "pak", "pack",
         "btl", "botol", "kg", "gr", "gram", "ltr", "liter", "sak", "bal", "pail", "slop", "kaleng", "sct", "sachet", "ekor", "butir", "biji", "buah"}
SKIP = re.compile(r"(?i)\b(sub ?total|total|tunai|kembali|kembalian|bayar|ppn|pajak|diskon|potongan|tanggal|tgl|faktur|invoice|no\.? ?nota|nota|alamat|telp|telepon|hp|"
                  r"terima kasih|kasir|sales|pelanggan|customer|jatuh tempo|jumlah item|banyak|keterangan|nama barang|qty|harga|jml)\b")


def _tokens_num(tok):
    t = tok.strip().strip("=@:;,")
    t = re.sub(r"(?i)^x(?=\d)|(?<=\d)x$", "", t)
    return parse_number(t)


def parse_line(line):
    text = re.sub(r"\s+", " ", str(line or "")).strip()
    if len(text) < 5 or SKIP.search(text):
        return None
    toks = text.split(" ")
    if len(toks) >= 4 and re.fullmatch(r"\d{1,3}[.)]?", toks[0]) and re.search(r"[A-Za-z]{2}", toks[1]):
        toks = toks[1:]
    tail, units = [], 0          # tail: [(token, nilai-angka-atau-None, is_unit)]
    while toks:
        t = toks[-1]
        low = t.lower().strip(".,:;")
        if low in UNITS and units == 0:
            units += 1
            tail.insert(0, (t, None, True)); toks.pop(); continue
        if low in ("x", "=", "@", "rp", "rp."):
            tail.insert(0, (t, None, False)); toks.pop(); continue
        v = _tokens_num(t)
        if v is not None and not re.search(r"[A-Za-z]{2}", t):
            tail.insert(0, (t, v, False)); toks.pop(); continue
        break
    num_pos = [k for k, x in enumerate(tail) if x[1] is not None]
    nums = [tail[k][1] for k in num_pos]
    if not nums:
        return None
    qi, ok = None, True
    qty = total = None
    if len(nums) >= 3:
        for i in range(len(nums) - 2, -1, -1):
            for j in range(i + 1, len(nums) - 1):
                q, p, t = nums[i], nums[j], nums[-1]
                if q > 0 and p > 0 and t > 0 and abs(q * p - t) <= max(2, 0.01 * t):
                    qi, qty, total = i, q, t
                    break
            if qi is not None:
                break
        if qi is None:
            qi, qty, total, ok = len(nums) - 3, nums[-3], nums[-1], False
    elif len(nums) == 2:
        a, b = nums
        qi = 0
        qty, total = (a, b) if a <= 9999 and b >= a else (b, a)
        ok = a <= 9999
    else:
        n = nums[0]
        qi = 0
        qty, total, ok = (1, n, False) if n >= 500 else (n, 0, False)
    cut = num_pos[qi]                       # semua yang berada sebelum jumlah kembali menjadi bagian nama
    name = " ".join(toks + [x[0] for x in tail[:cut]]).strip(" -:.,")
    unit = next((x[0].lower().strip(".,:;") for x in tail[cut:] if x[2]), "pcs")
    if len(re.findall(r"[A-Za-z]", name)) < 3 or not qty or qty <= 0 or qty > 100000:
        return None
    return {"name": name, "qty": int(round(qty)), "unit": unit, "total": int(round(total or 0)), "price": 0, "check": (not ok) or not total}


def parse_nota_lines(lines):
    items = [it for it in (parse_line(l) for l in lines) if it]
    return items[:MAX_ROWS]


def _orient_variants(raw):
    """Foto nota dari HP sering miring/tidur. Kembalikan (derajat, bytes) berurutan dari yang paling mungkin."""
    try:
        from PIL import Image, ImageOps
        import io
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")   # patuhi tanda rotasi dari kamera
    except Exception:
        return [(0, raw)]
    landscape = img.width > img.height * 1.15
    order = [90, 270, 0, 180] if landscape else [0, 90, 270, 180]
    out = []
    for deg in order:
        im = img.rotate(deg, expand=True) if deg else img   # rotate() berlawanan arah jarum jam
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        out.append((deg, b.getvalue()))
    return out


def _score(result):
    its = result["items"]
    good = [it for it in its if not it.get("check")]
    return (len(good), len(its), len(result["lines"]))


def read_nota_image(raw):
    """Baca foto nota. Orientasi (tegak/tidur/terbalik) dicoba otomatis; hasil terbaik dipakai."""
    import ocr_topup
    best, best_s, tried = None, (-1, -1, -1), 0
    for deg, data in _orient_variants(raw):
        found = ocr_topup.run_ocr(data)
        lines = ocr_topup.items_to_lines(found)
        res = {"lines": lines, "items": parse_nota_lines(lines), "rotated": deg}
        sc = _score(res)
        tried += 1
        if sc > best_s:
            best, best_s = res, sc
        # sudah meyakinkan: berhenti (hemat waktu)
        if sc[0] >= 3 and sc[0] >= 0.6 * max(1, sc[1]):
            break
    return best
