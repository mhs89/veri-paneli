"""Tek seferlik: KAP fon bildirimleri sayfasının çağırdığı API adresleri (sayfanın kendi JS dosyalarından)."""
import re

import httpx

B = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"}
K = "https://www.kap.org.tr"
s = httpx.get(K + "/tr/fon-bildirimleri/aku-ak-portfoy-bist-30-endeksi-hisse-senedi-tl-fonu-hisse-senedi-yogun-fon",
              headers=B, timeout=60).text
js = sorted(set(re.findall(r'(/_next/static/chunks/[^"\\ ]+\.js)', s)))
print("js", len(js))
bulunan = {}
for u in js:
    try:
        t = httpx.get(K + u, headers=B, timeout=60).text
    except Exception:
        continue
    for m in re.finditer(r'api/disclosure[a-zA-Z/\-{}$`.]*', t):
        bulunan.setdefault(m.group(0), t[max(0, m.start() - 250): m.end() + 350].replace("\n", " "))
for k, v in bulunan.items():
    print("==", k, "\n  ", v[:600])
