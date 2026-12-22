import sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import tms29, evren
tms29.yukle(); K34 = tms29.carpan((2026, 3), (2025, 4)); K32 = tms29.carpan((2026, 3), (2026, 2)); K31 = tms29.carpan((2026, 3), (2026, 1))
from borsapy._providers.isyatirim import get_isyatirim_provider
p = get_isyatirim_provider(); par, n = int(sys.argv[1]), int(sys.argv[2])
kodlar = (Path(__file__).parent / "kalan.txt").read_text().split()[par::n]
AD = ("Hisse Senedi İhraç Primleri", "Kardan Ayrılan Kısıtlanmış Yedekler")
def bir(k):
    try:
        d = p._fetch_financial_table(symbol=k, table_name="", financial_group="XI_29", periods=[(2026, 9), (2026, 6), (2026, 3), (2025, 12)])
    except Exception as e: return k, "hata"
    if d is None or d.empty or "2026Q3" not in d: return k, "yok"
    d.index = [str(i).strip() for i in d.index]; kanit = []
    for a in AD:
        if a not in d.index: continue
        v = pd.to_numeric(d.loc[a] if d.loc[a].ndim == 1 else d.loc[a].iloc[0], errors="coerce")
        q3, q2, q1, q4 = (v.get(c) for c in ("2026Q3", "2026Q2", "2026Q1", "2025Q4"))
        if not q3 or pd.isna(q3) or not q2 or pd.isna(q2): continue
        if abs(q3 / q2 - 1) < .002: kanit.append("N")
        elif abs(q3 / q2 / K32 - 1) < .004: kanit.append("E")
        if q1 and not pd.isna(q1):
            if abs(q3 / q1 - 1) < .002: kanit.append("N")
            elif abs(q3 / q1 / K31 - 1) < .006: kanit.append("E")
        if q4 and not pd.isna(q4):
            if abs(q4 / q3 / K34 - 1) < .004: kanit.append("N")
            elif abs(q4 / q3 - 1) < .002: kanit.append("E")
    return k, "".join(kanit) or "belirsiz"
with ThreadPoolExecutor(3) as h: s = dict(h.map(bir, kodlar))
g = {}
for k, v in s.items():
    t = v if v in ("hata", "yok", "belirsiz") else ("NOMINAL" if "E" not in v else "TMS29" if "N" not in v else "KARISIK")
    g.setdefault(t, []).append(k + (":" + v if t == "KARISIK" else ""))
for t, l in g.items(): print("SONUC", t, len(l), " ".join(l) if t != "TMS29" else "")

for k in ("THYAO", "EREGL", "BIMAS"):
    d = p._fetch_financial_table(symbol=k, table_name="", financial_group="XI_29", periods=[(2024, 12), (2023, 12), (2024, 9), (2023, 9)])
    d.index = [str(i).strip() for i in d.index]; print("ESKI", k, d.loc["Satış Gelirleri"].to_dict())
