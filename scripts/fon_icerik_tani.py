"""Tek seferlik tanı (3): fon bildirim sorgusu fundOid ile; PDF'in hisse bölümü. Herkese açık veri."""
import io
import re

import httpx

B = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
K = "https://www.kap.org.tr"
for kod, oid in [("AKU", "33E5FED7E65700EAE0530A4A622B2AEA"), ("MMH", "4028328c71bc39c0017218e307c43a95")]:
    for adres in [f"/tr/bildirim-sorgu-sonuc?member={oid}", f"/tr/bildirim-sorgu-sonuc?fund={oid}"]:
        try:
            s = httpx.get(K + adres, headers=B, timeout=60, follow_redirects=True).text
            b = re.findall(r'publishDate\\":\\"([^\\"]+)\\".*?disclosureIndex\\":(\d+).*?title\\":\\"([^\\"]+)\\"', s)
            print("==", kod, adres[-45:], len(s), len(b), [x for x in b if "Portföy" in x[2]][:3] or b[:3])
        except Exception as e:
            print("==", kod, adres, type(e).__name__, e)
r = httpx.get(f"{K}/tr/api/file/download/4028328c9f0a0859019f1e4a0f37038c", headers=B, timeout=60)
from pypdf import PdfReader
t = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
sat = [x for x in t.splitlines() if x.strip()]
i = next((n for n, x in enumerate(sat) if "PORTFÖY" in x.upper() and "DEĞER" in x.upper() and n > 40), 45)
print("== PDF satır", len(sat), "başlangıç", i)
for x in sat[i:i + 110]:
    print("  ", x[:150])
