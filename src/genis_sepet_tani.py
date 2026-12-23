"""Veri tanısı 11: düzeltilmiş seride kalan büyük haftalık sıçramalar, sonra kapı. (birleştirilmez)"""
import pandas as pd
from src import genis_kur as gk

v = gk.Veri()
g = v.duz.pct_change(fill_method=None)
for k in sorted({k for d in v.ev.values() for k in d}):
    for t, x in g[k][(g[k] > 0.62) | (g[k] < -0.42)].items():
        ic = any(k in v.ev[a] and a <= t <= a + pd.Timedelta(days=375) for a in v.ev)
        print(k, t.date(), round(float(x), 2), "bülten", round(float(v.hk[k].at[t] / v.hk[k].shift(1).at[t] - 1), 2), "TUTULABİLİR" if ic else "")
gk.kapi(v)
