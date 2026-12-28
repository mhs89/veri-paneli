"""Test dalı: seçili şirketlerin yıllık faaliyet raporundan 'beklenti / gerçekleşen' geçen sayfalar (KAP PDF eki). arg: yıl parça toplam"""
import gzip, io, json, re, sys, time
from datetime import date, timedelta
from pathlib import Path
import httpx
from src import kap_akisi, kap_anlasma as ka, doviz_borcu as db
yil, i, n = map(int, sys.argv[1:4])
KOD = set(Path("tani/kodlar.txt").read_text().split())
T = str.maketrans({"İ": "i", "I": "ı"})
a, son, bul = (date(2026, 10, 15), date(2026, 11, 25), {}) if yil == 2026 else (date(yil + 1, 1, 20), date(yil + 1, 5, 20), {})
hata = []
while a <= son:
    b = min(a + timedelta(days=6), son)
    try:
        for x in kap_akisi._sor(a, b, "FR", 8):
            ko = [k.strip() for k in str(x.get("stockCodes") or "").split(",")]
            k = next((k for k in ko if k in KOD), None)
            if k and "faaliyet raporu" in str(x.get("subject")).translate(T).lower():
                bul.setdefault(k, []).append([str(x["disclosureIndex"]), x["publishDate"], x["subject"], x.get("year"), x.get("ruleTypeTerm") or x.get("period")])
    except Exception as e:
        hata.append([a.isoformat(), str(e)[:60]])
    a = b + timedelta(days=1); time.sleep(1.5)
c = httpx.Client(headers=ka.BASLIK, timeout=60, follow_redirects=True)
A = re.compile(r"(?i)beklenti|guidance|hedef(?:ler|leri|i)?\b|gerçekleş|favök marj|fvaök|özkaynak k[aâ]rlılığ|net faiz marj|satış hacmi|satış adetleri|rafineri marj")
out, bas = {}, time.time()
for k in sorted(bul)[i::n]:
    if time.time() - bas > 1700: hata.append([k, "sure"]); continue
    try:
        from pypdf import PdfReader
        l = sorted(bul[k], key=lambda z: ("Konsolide" not in z[2] or "Olmayan" in z[2], int(z[0])))
        r = ka._yeniden(lambda: c.get(ka.KAP_URL.format(no=l[0][0])), deneme=5)
        ek = db.pdf_ekleri(r.text); s = []
        for u in ek[:1]:
            b = ka._yeniden(lambda: c.get(u).content, deneme=4); z = b.find(b"%PDF", 0, 4096)
            for q, p in enumerate(PdfReader(io.BytesIO(b[z:])).pages[:260]):
                try: m = p.extract_text() or ""
                except Exception: continue
                m = re.sub(r"\s+", " ", m)
                if len(A.findall(m)) >= 2: s.append([q + 1, m[:7000]])
        out[k] = {"liste": l, "ek": ek, "s": s}
    except Exception as e:
        hata.append([k, f"{type(e).__name__}: {e}"[:80]])
    time.sleep(1)
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/fr_{yil}_{i}.json.gz").write_bytes(gzip.compress(json.dumps({"r": out, "hata": hata, "kod": sorted(bul)}, ensure_ascii=False).encode()))
print(len(out), hata[:5])
