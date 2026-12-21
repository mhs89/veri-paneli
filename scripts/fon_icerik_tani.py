"""Tek seferlik tanı: KAP 'Portföy Dağılım Raporu' bildiriminden fonun hisse listesi okunabiliyor mu?
Herkese açık fon bildirimi; çıktı iş kaydına basılır. Uygulamaya girmez."""
import io
import re
import sys

import httpx

BASLIK = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
NO = sys.argv[1:] or ["1622700", "1605689"]
for no in NO:
    print(f"== {no}")
    for url in (f"https://www.kap.org.tr/tr/api/BildirimPdf/{no}", f"https://www.kap.org.tr/tr/Bildirim/{no}"):
        try:
            r = httpx.get(url, headers=BASLIK, timeout=60, follow_redirects=True)
            c = r.content
            print(url[-30:], r.status_code, r.headers.get("content-type"), len(c), c[:8])
            if c[:4] == b"%PDF" or b"%PDF" in c[:4096]:
                from pypdf import PdfReader
                t = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(c[c.find(b"%PDF"):])).pages)
            else:
                t = re.sub(r"<[^>]+>", " ", c.decode("utf-8", "ignore")).replace("\\n", " ")
            kodlar = sorted(set(re.findall(r"\b([A-Z]{4,5})\b", t)))
            print("  karakter", len(t), "| hisse kodu gibi", len(kodlar), kodlar[:40])
            i = t.find("HİSSE")
            print("  ", re.sub(r"\s+", " ", t[max(0, i - 200): i + 900]) if i >= 0 else re.sub(r"\s+", " ", t[:900]))
            dl = sorted(set(re.findall(r'download\\?/([0-9a-fA-F]{20,})', c.decode("utf-8", "ignore"))))
            print("  ekler", dl[:5])
        except Exception as e:
            print("  hata", type(e).__name__, e)
