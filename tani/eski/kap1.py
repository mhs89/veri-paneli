import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from kap_oku import satirlar
from borsapy._providers.kap import get_kap_provider
B0 = time.time()
def kap(k):
    s = ["##### KAP " + k]
    try:
        df = get_kap_provider().get_disclosures(k, limit=400)
        fr = df[df["Title"].astype(str).str.strip() == "Finansal Rapor"]
        s.append(str([(r.Date[:10], r.URL.split('/')[-1]) for r in fr.itertuples()]))
        sec = [r for r in fr.itertuples()]
        son = sec[:1]
        yil = [r for r in sec if r.Date[3:10] in ("01.2026", "02.2026", "03.2026")][:1]
        for r in son + (yil if k in ("THYAO", "EREGL", "BIMAS", "ALBRK") else []):
            s.append("== " + r.Date)
            s += [f"  {a}: {b}" for a, b in satirlar(r.URL)]
    except Exception as e: s.append(f"HATA {type(e).__name__} {str(e)[:200]}")
    s.append(f"sure {time.time()-B0:.0f}")
    return "\n".join(s)
with ThreadPoolExecutor(6) as h:
    for r in h.map(kap, "THYAO EREGL BIMAS LINK ALBRK KCHOL TUPRS EKGYO ANSGR ISMEN PETKM GARAN".split()): print(r, flush=True)
