import re, sys, html
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx, pandas as pd
from src import metrikler, sirket_raporu as sr, oranlar as o, kap_anlasma as ka
from borsapy._providers.kap import get_kap_provider
KOD = "THYAO LINK ALBRK GARAN KCHOL TUPRS EREGL EKGYO ANSGR KTLEV ISMEN PETKM BIMAS".split()
def duz(s):
    s = s.replace('\\u003c','<').replace('\\u003e','>').replace('\\"','"').replace('\\n',' ').replace('\\t',' ')
    return s
for k in KOD:
    print("=====", k)
    try:
        t = sr.temel_tablolar(k, k in metrikler.BANKALAR)
        g = t["gelir"]; tur = o.tablo_turu(g, t["format"]); print("format", t["format"], tur, "sutun", list(g.columns)[:12], "satir", len(g))
        ky = o.kalemleri_ayikla(g, tur)
        for ad, s in ky.items(): print("  ", ad, {q: round(v/1e6) for q, v in list(s.items())[:6]})
        if k in ("TUPRS", "ALBRK", "ANSGR"): print("KALEMLER", [str(i) for i in g.index])
    except Exception as e: print("HATA", type(e).__name__, str(e)[:200])
    try:
        df = get_kap_provider().get_disclosures(k, limit=300)
        print("KAP", len(df), [(r.Date, r.Title, r.URL.split("/")[-1]) for r in df.head(6).itertuples()])
        fr = df[df["Title"].astype(str).str.contains("Finansal Rapor")].head(2)
        for i, r in enumerate(fr.itertuples()):
            m = httpx.get(r.URL, headers=ka.BASLIK, timeout=60, follow_redirects=True).text
            print("FR", r.Date, r.Title, r.URL, len(m), "tr:", m.count("<tr"), m.count("\\u003ctr"))
            if i: continue
            d = duz(m); satir = re.findall(r"<tr.*?</tr>", d, re.S)
            print("satir", len(satir))
            say = 0
            for s in satir:
                h = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip() for x in re.findall(r"<t[dh].*?</t[dh]>", s, re.S)]
                h = [x for x in h if x]
                y = " | ".join(h)
                if re.search(r"parasal pozisyon|sunum para|finansal tablo nite|hasılat|DÖNEM KARI|esas faaliyet k|işletme faaliyetlerinden n|Net dönem|cari dönem", y, re.I) and say < 25:
                    print("   ", y[:400]); say += 1
    except Exception as e: print("KAP HATA", type(e).__name__, str(e)[:200])
