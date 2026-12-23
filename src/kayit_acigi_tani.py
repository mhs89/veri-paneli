"""Yalnız test dalı: eksik hisselerin nedeni (herkese açık veri)."""
import json
import borsapy as bp
import pandas as pd
from src import sinyal_testi as st
tum = {c["symbol"] for c in bp.Index("XUTUM").components}
o = {"XUTUM": len(tum)}
for k in ("ALARK", "EMPAE", "PEKGY", "GUNDG"):
    h = st.uzun_tarihce(bp.Ticker(k), "2024-01-01", k)
    i = pd.DatetimeIndex(h.index).tz_localize(None)
    o[k] = {"xutum": k in tum, "ilk": str(i[0].date()), "gun": len(h), "gun_10_aralik": int((i <= pd.Timestamp("2026-12-10")).sum())}
print(json.dumps(o))
