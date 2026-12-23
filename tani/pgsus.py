"""PGSUS adil değeri neden değişti: aynı evrende girdi ve modeller."""
import os, sys, json
sys.path.insert(0, os.getcwd())
import pandas as pd
from src import evren, adil_aralik as aa, tms29
tms29.yukle()
ev = evren.evren_verisi(tanilama=False); ev.index = ev.index.astype(str)
o = pd.read_csv("data/oranlar.csv", index_col="kod")
print("TARAF", os.environ["TARAF"]); print(o.loc["PGSUS"].to_string())
alt = aa.alt_sektor_haritasi(); g, u = aa.grup_uyeleri("PGSUS", ev, alt); print("GRUP", g, u)
s = [c for c in ("fk", "pddd", "fd_favok", "roe", "piyasa_degeri_mn_tl", "net_borc_mn_tl", "net_borc_favok") if c in ev]
print(ev.loc[[x for x in u if x in ev.index], s].to_string())
try:
    r = aa.hesapla("PGSUS", ev, float(ev.at["PGSUS", "kapanis_isy"])); r.pop("uyeler", None); print(json.dumps(r, ensure_ascii=False, default=str, indent=1)[:5000])
except Exception as e: print("HATA", type(e).__name__, e)
