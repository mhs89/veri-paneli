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
            if rol[0] == "6": continue
            s.append(f"[{rol}] {[(str(a) if a else '', str(c)) for a, c in t['sutunlar']]} satir {len(t['satirlar'])}")
            for a, v in t["satirlar"].items():
                if tam or any(q in a for q in ("Revenue", "ProfitLoss")): s.append(f"  {a} {[None if q is None else int(q) for q in v]}")
    except Exception as e: s.append(f"HATA {type(e).__name__} {str(e)[:200]}")
    return "\n".join(s)
L = [("TUPRS", 1694197, 1), ("GARAN", 1689152, 1), ("GARAN2", 1689151, 0), ("ALBRK2", 1693431, 0), ("ANSGR", 1688576, 1), ("KTLEV", 1645958, 1), ("ISMEN", 1696009, 0), ("KCHOL", 1695371, 0), ("TUPRS25", 1554106, 0), ("EKGYO2", 1694499, 0)]
with ThreadPoolExecutor(5) as h:
    for r in h.map(oku, L): print(r, flush=True)
import re, collections
for k, no in [("KCHOL", 1695371), ("GARAN2", 1689151), ("ANSGR", 1688576), ("KTLEV", 1645958)]:
    d = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True).text
    for a, b in kb._KACIS: d = d.replace(a, b)
    c = collections.Counter(re.sub(r"\d+", "N", x) for x in re.findall(r'<tr class="([^"]*)"', d)); print("SINIF", k, c.most_common(12))
    print("ROL", k, collections.Counter(re.findall(r'<tr class="(\S+?)-row-\d+', d)).most_common(20))
