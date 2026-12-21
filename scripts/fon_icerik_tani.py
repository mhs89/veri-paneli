"""Tek seferlik tanı (4): fon sayfasından son bildirimler. Herkese açık veri."""
import re

import httpx

B = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
K = "https://www.kap.org.tr"
s = httpx.get(K + "/tr/YatirimFonlari/YF", headers=B, timeout=90).text.replace('\\"', '"')
for kod in ["AKU", "MMH", "KZL"]:
    m = re.search(r'"permaLink":"([^"]+)","title":"[^"]*","fundCode":"%s"' % kod, s) or \
        re.search(r'"fundCode":"%s"[^}]*?"permaLink":"([^"]+)"' % kod, s)
    p = m.group(1) if m else None
    print("==", kod, p)
    if not p:
        i = s.find(f'"fundCode":"{kod}"')
        print("   ", s[i - 400:i + 400])
        continue
    for tur in ["genel", "ozet", "bildirimler"]:
        try:
            r = httpx.get(f"{K}/tr/fon-bilgileri/{tur}/{p}", headers=B, timeout=60, follow_redirects=True)
            t = r.text.replace('\\"', '"')
            b = re.findall(r'"publishDate":"([^"]+)".*?"disclosureIndex":(\d+).*?"title":"([^"]+)"', t)
            idx = sorted(set(re.findall(r'disclosureIndex"?:?\s*"?(\d{6,})', t)))[-5:]
            links = sorted(set(re.findall(r'/tr/[a-zA-Z\-]*[Bb]ildirim[a-zA-Z\-/]*[^"\\ ]{0,80}', t)))[:8]
            api = sorted(set(re.findall(r'/tr/api/[a-zA-Z/\-]+', t)))[:15]
            print("  ", tur, r.status_code, len(t), "b", len(b), [x for x in b if "Portföy" in x[2]][:2] or b[:2],
                  "idx", idx, "\n     links", links, "\n     api", api)
        except Exception as e:
            print("  ", tur, type(e).__name__, e)
