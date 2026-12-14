"""Geçici yoklama: KAP bildirim detay sayfasının yapısı ve hisse bildirim listesinin derinliği."""
import re, sys, html
import httpx
from collections import Counter

H = {"User-Agent": "Mozilla/5.0 (veri-paneli kisisel takip)"}
c = httpx.Client(headers=H, timeout=25, follow_redirects=True)

r = c.get("https://www.kap.org.tr/robots.txt")
print("ROBOTS", r.status_code); print(r.text[:600])

from borsapy._providers.kap import get_kap_provider
kp = get_kap_provider()
ANAHTAR = ["iş ilişkisi", "sözleşme", "ihale", "sipariş"]
def k(s): return (s or "").replace("İ", "i").replace("I", "ı").lower()
secilen = []
for kod in ["ASELS", "KONTR", "YEOTK", "ALTNY", "SDTTR", "EUPWR", "GESAN", "TUPRS"]:
    try:
        df = kp.get_disclosures(kod, limit=2000)
    except Exception as e:
        print("LISTE", kod, "hata", e); continue
    es = [t for t in df["Title"] if any(a in k(t) for a in ANAHTAR)]
    print("LISTE", kod, "adet", len(df), "en_eski", df["Date"].iloc[-1] if len(df) else None, "is_iliskisi", len(es))
    print("  basliklar", Counter(df["Title"]).most_common(6))
    for _, row in df.iterrows():
        if any(a in k(row["Title"]) for a in ANAHTAR) and len([s for s in secilen if s[0] == kod]) < 1:
            secilen.append((kod, row["URL"], row["Title"], row["Date"]))

def temizle(t):
    t = t.replace('\\"', '"').replace("\\n", " ").replace("\\u003c", "<").replace("\\u003e", ">").replace("\\u0026", "&")
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))

for kod, url, baslik, tarih in secilen[:5]:
    r = c.get(url)
    t = r.text
    print("\nDETAY", kod, tarih, baslik, r.status_code, len(t))
    print("  api_yollari", sorted(set(re.findall(r'/(?:tr|en)?/?api/[A-Za-z0-9_/\-]+', t)))[:15])
    print("  anahtarlar", sorted(set(re.findall(r'\\"([a-zA-Z]{4,30})\\":', t)))[:80])
    i = t.find("Açıklamalar")
    print("  aciklamalar_konum", i, "html_icerik_isareti", t.count("\\u003c"), t.count("<td"))
    d = temizle(t)
    j = d.find("Açıklamalar")
    print("  METIN:", d[j:j + 900] if j >= 0 else d[:600])
    for m in re.finditer(r"(TL|USD|EUR|Avro|Euro|Dolar|ABD)", d):
        print("  PARA:", d[max(0, m.start() - 120): m.end() + 40]); break
