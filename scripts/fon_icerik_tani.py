"""Tek seferlik tanı (2): KAP portföy dağılım raporu eki, fon listesi ve fon bildirim sorgusu.
Herkese açık fon bildirimi; çıktı iş kaydına basılır. Uygulamaya girmez."""
import io
import re

import httpx

B = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
K = "https://www.kap.org.tr"


def metin(c: bytes) -> str:
    if c[:2] == b"PK":
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(c))
        print("   zip:", z.namelist()[:5])
        if any(n.startswith("xl/") for n in z.namelist()):
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(c), read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets[:2]:
                for row in ws.iter_rows(values_only=True):
                    out.append(" | ".join("" if v is None else str(v) for v in row))
            return "\n".join(out)
        return ""
    if b"%PDF" in c[:4096]:
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(c[c.find(b"%PDF"):])).pages)
    if c[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        import xlrd
        wb = xlrd.open_workbook(file_contents=c)
        sh = wb.sheet_by_index(0)
        return "\n".join(" | ".join(str(v) for v in sh.row_values(i)) for i in range(sh.nrows))
    return c[:3000].decode("utf-8", "ignore")


for ek in ["4028328c9f0a0859019f1e4a0f37038c", "4028328c9d7b22d3019e1831dce84978"]:
    r = httpx.get(f"{K}/tr/api/file/download/{ek}", headers=B, timeout=60, follow_redirects=True)
    print("== ek", ek, r.status_code, r.headers.get("content-type"), r.headers.get("content-disposition"), len(r.content))
    try:
        t = metin(r.content)
        satir = [s for s in t.splitlines() if s.strip()]
        print("   satır", len(satir))
        for s in satir[:45]:
            print("   ", s[:160])
    except Exception as e:
        print("   hata", type(e).__name__, e)

for adres in ["/tr/YatirimFonlari/YF", "/tr/fon-bilgileri/genel/aku"]:
    try:
        r = httpx.get(K + adres, headers=B, timeout=60, follow_redirects=True)
        s = r.text.replace('\\"', '"')
        print("== sayfa", adres, r.status_code, len(s), str(r.url)[-60:])
        for kod in ["AKU", "MMH", "ZPX30"]:
            i = s.find(f'"{kod}"')
            print("  ", kod, s[max(0, i - 300): i + 200].replace("\n", " ") if i >= 0 else "yok")
    except Exception as e:
        print("   hata", type(e).__name__, e)

oid = "402821814da3a99c014e20c15812413b"
r = httpx.get(f"{K}/tr/bildirim-sorgu-sonuc?member={oid}", headers=B, timeout=60, follow_redirects=True)
s = r.text
bas = re.findall(r'publishDate\\":\\"([^\\"]+)\\".*?disclosureIndex\\":(\d+).*?title\\":\\"([^\\"]+)\\"', s)
print("== sorgu", r.status_code, len(s), "bildirim", len(bas))
for b in bas[:12]:
    print("  ", b)
