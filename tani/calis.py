import re, sys, html, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx, pandas as pd
from src import metrikler, sirket_raporu as sr, oranlar as o, kap_anlasma as ka
from borsapy._providers.kap import get_kap_provider
KOD = "THYAO LINK ALBRK GARAN KCHOL TUPRS EREGL EKGYO ANSGR KTLEV ISMEN PETKM BIMAS".split()
B0 = time.time()
def mali(k):
    s = ["===== " + k]
    for grup in sr._grup_sirasi(k in metrikler.BANKALAR):
        try:
            g = sr.uzun_ceyrekler(k, grup, 8)
            if g.empty: continue
        except Exception as e:
            s.append(f"{grup} {type(e).__name__}"); continue
        tur = o.tablo_turu(g, grup); s.append(f"format {grup} {tur} {list(g.columns)} satir {len(g)}")
        for ad, d in o.kalemleri_ayikla(g, tur).items(): s.append(f"  {ad} " + str({q: round(v/1e6) for q, v in list(d.items())[:7]}))
        if k in ("TUPRS", "ALBRK", "ANSGR"): s.append("KALEMLER " + str([str(i) for i in g.index]))
        break
    s.append(f"sure {time.time()-B0:.0f}")
    return "\n".join(s)
def kap(k):
    s = ["##### KAP " + k]
    try:
        df = get_kap_provider().get_disclosures(k, limit=300)
        s.append(f"{len(df)} " + str([(r.Date, r.Title, r.URL.split('/')[-1]) for r in df.head(5).itertuples()]))
        fr = df[df["Title"].astype(str).str.contains("Finansal Rapor")].head(2)
        for i, r in enumerate(fr.itertuples()):
            s.append(f"FR {r.Date} {r.Title} {r.URL}")
            if i: continue
            m = httpx.get(r.URL, headers=ka.BASLIK, timeout=25, follow_redirects=True).text
            d = m.replace('\\u003c', '<').replace('\\u003e', '>').replace('\\"', '"').replace('\\n', ' ').replace('\\t', ' ')
            s.append(f"uzunluk {len(m)} tr {d.count('<tr')} td {d.count('<td')}")
            for a in ("arasal Pozisyon", "Sunum Para", "Hasılat", "3 Aylık", "Cari Dönem"):
                j = d.find(a); s.append(f"  [{a}] n={d.count(a)} " + (re.sub(r"\s+", " ", re.sub(r"<[^>]{0,300}>", "|", d[j-50:j+900]))[:400] if j > 0 else ""))
    except Exception as e: s.append(f"HATA {type(e).__name__} {str(e)[:200]}")
    s.append(f"sure {time.time()-B0:.0f}")
    return "\n".join(s)
with ThreadPoolExecutor(8) as h:
    a = [h.submit(kap, k) for k in KOD] + [h.submit(mali, k) for k in KOD]
    for f in a: print(f.result(), flush=True)
