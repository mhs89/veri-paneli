import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
from src import kap_anlasma as ka, kap_bilanco as kb
def oku(x):
    k, no, tam = x; b = time.time(); s = [f"##### {k} {no}"]
    try:
        m = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True).text; t1 = time.time()
        r = kb.ayristir(m); s.append(f"{r['nitelik']} {r['carpan']} {r['para']} indir {t1-b:.1f} ayristir {time.time()-t1:.1f}")
        for rol, t in r["tablolar"].items():
            if rol[0] in "64" or rol[:4] in ("2105", "5100"): continue
            s.append(f"[{rol}] {[(str(a) if a else '', str(c)) for a, c in t['sutunlar']]} satir {len(t['satirlar'])}")
            for a, v in t["satirlar"].items():
                if any(v) and (tam or any(q in a for q in ("Revenue", "ProfitLoss", "Borrow", "Borow", "GrossProf", "IncomeStat", "Monetary", "Depreciation", "NoncurrentAssets", "InvestmentProperty"))): s.append(f"  {a} {[None if q is None else int(q) for q in v]}")
    except Exception as e: s.append(f"HATA {type(e).__name__} {str(e)[:200]}")
    return "\n".join(s)
L = [("GARAN2", 1689151, 1), ("ALBRK2", 1693431, 1), ("ANSGR", 1688576, 1), ("THYAO", 1691983, 1), ("BIMAS", 1695704, 1), ("KTLEV", 1645958, 0)]
with ThreadPoolExecutor(5) as h:
    for r in h.map(oku, L): print(r, flush=True)
