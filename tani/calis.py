import sys, time, json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import sirket_raporu as sr, tms29, evren
B0 = time.time()
print("TUFE", tms29.yukle(), {q: round(tms29.carpan((2026, 3), q) or 0, 4) for q in [(2025, 3), (2025, 4), (2026, 1), (2026, 2)]})
from borsapy._providers.isyatirim import get_isyatirim_provider
p = get_isyatirim_provider()
kodlar = sorted(set(evren.endeks_uyeleri("XUTUM")))
print("evren", len(kodlar))
def bir(k):
    try:
        d = p._fetch_financial_table(symbol=k, table_name="", financial_group="XI_29", periods=[(2026, 9), (2026, 6), (2026, 3), (2025, 12)])
        if d is None or d.empty: return k, None
        d.index = [str(i).strip() for i in d.index]
        return k, d
    except Exception as e: return k, f"{type(e).__name__}"
with ThreadPoolExecutor(10) as h: son = dict(h.map(bir, kodlar))
iyi = {k: v for k, v in son.items() if isinstance(v, pd.DataFrame)}
print("tablo", len(iyi), "sure", round(time.time() - B0))
ad = list(iyi["BIMAS"].index); print("KALEM", ad[45:147])
for k in ("BIMAS", "THYAO", "EREGL", "TUPRS", "PETKM", "PGSUS", "ENKAI", "KCHOL"):
    d = iyi.get(k)
    if d is None: print(k, son.get(k)); continue
    print("##", k, list(d.columns))
    i0 = ad.index("Özkaynaklar") if "Özkaynaklar" in ad else 60
    for i in range(i0, i0 + 16):
        v = pd.to_numeric(d.iloc[i], errors="coerce")
        if v.abs().max() > 0: print("   ", d.index[i], [round(x / 1e6, 1) for x in v])
