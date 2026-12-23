import os, sys
sys.path.insert(0, os.getcwd())
import pandas as pd
from src import evds, birlesik_strateji as bs, fonlar as fn
import borsapy as bp
t = bp.TCMB().history("policy", period="max"); print(t.tail(12).to_string())
i = bp.Inflation().tufe(start="2026-01-01").sort_index(); print(i.tail(12).to_string())
df = evds.cek({"politika": "TP.APIFON4", "repo": evds.POLITIKA_YEDEK}, bas="01-06-2026"); print(df.iloc[::10].to_string()); print(df.tail(12).to_string())
print("yedek", evds.politika_faizi_yedek(), evds.tufe_yillik_yedek())
for k in ("KTV", "ZBB"):
    s = fn.fon_gecmis(k); print(k, None if s is None else s.tail(4).to_dict())
