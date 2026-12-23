"""Veri tanısı 3: fiyat düzeltmesi ve sermaye günü sapmaları. (birleştirilmez)"""
import numpy as np
import pandas as pd

from src import genis_kur as gk, genis_veri as gv
from src import oranlar as orn

v = gk.Veri()
ham = pd.DataFrame({k: v.f["ham"].get(gk.yeni_ad(k)) for k in v.kodlar if v.f["ham"].get(gk.yeni_ad(k)) is not None}).reindex(v.hk.index)
ko = list(ham.columns)
b, h, d = (x / x.shift(1) for x in (v.hk[ko], ham, v.duz[ko]))
def ad(k, t):
    c = v.sermaye_yolu(k); i = c.index.get_loc(t)
    s = v._sermaye_serisi(k); q = [f"{gk.AN(x)}:{y/1e6:.0f}" for x, y in s.items() if abs((pd.Timestamp(x[0], x[1]*3, 28) - t).days) < 220]
    tm = v.f["temettu"].get(gk.yeni_ad(k)); tm = 0 if tm is None else float(tm.reindex([t]).fillna(0).iloc[0])
    o = {a: round(z/1e6) for a, z in (v.f["olay"].get(gk.yeni_ad(k)) or {}).items() if abs((pd.Timestamp(a) - t).days) < 220}
    return f"{k} {t.date()} bülten {b.at[t,k]:.3f} TVham {h.at[t,k]:.3f} düz {d.at[t,k]:.3f} temettü {tm:.3f} | {' '.join(q)} | olay {o}"
f1 = (h / d).stack(); f1 = f1[(f1 - 1).abs() > 0.03]
print("== TV ham ile düzeltilmiş ayrışan", len(f1))
for (t, k), _ in list(f1.items())[:90]:
    if pd.notna(b.at[t, k]): print(ad(k, t))
f2 = (b / h).stack(); f2 = f2[(f2 - 1).abs() > 0.05]
print("== bülten ile TV ham ayrışan", len(f2))
n = 0
for (t, k), x in f2.items():
    c = v.sermaye_yolu(k); i = c.index.get_loc(t); y = c.iloc[max(0, i-1):i+1]
    r = y.iloc[-1] / y.iloc[0] if len(y) == 2 else np.nan
    if not (r > 1.001): 
        n += 1
        if n <= 70: print(ad(k, t))
print("sermaye haftası tutmayan", n)
for k in ("KOZAL", "TRALT", "KOZAA", "IPEKE", "KIPA", "SURGY", "CATES"):
    l = sorted((x[2], x[0], x[1]) for x in gv.yayin(v.liste, k).values()); print(k, l[:6])
from src import kap_denetimi as kd
s = [(k, q) for t, e in v.ev.items() for k in e for q in [gv.aciklanan(v.yayin(k), t)] if q]
print("benzersiz (kod, dönem):", len(set(s)), "yıl sonuyla:", len(set(s) | {(k, (q[0]-1, 4)) for k, q in s if q[1] != 4}))
