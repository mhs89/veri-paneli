"""Test dalı: metni okunamayan sunum sayfalarının resmi. tani/is_r.json: [[no, ek sırası, [sayfalar; eksi = sondan]]]"""
import json, sys, time
from pathlib import Path
import httpx, pypdfium2 as pdfium
from src import kap_anlasma as ka, doviz_borcu as db
Path("cikti/r").mkdir(parents=True, exist_ok=True)
c = httpx.Client(headers=ka.BASLIK, timeout=60, follow_redirects=True)
for no, k, sayfa in json.loads(Path("tani/is_r.json").read_text()):
    try:
        ek = db.pdf_ekleri(ka._getir(no, c, deneme=5))
        b = ka._yeniden(lambda: c.get(ek[k]).content, deneme=4); z = b.find(b"%PDF", 0, 4096)
        d = pdfium.PdfDocument(b[z:])
        for s in sayfa:
            i = s - 1 if s > 0 else len(d) + s
            if 0 <= i < len(d):
                p = d[i]; g = p.render(scale=900 / max(p.get_size())).to_pil().convert("L"); g.save(f"cikti/r/{no}_{i+1}.jpg", quality=45)
        print(no, len(d))
    except Exception as e:
        print("HATA", no, type(e).__name__, str(e)[:80])
    time.sleep(1)
