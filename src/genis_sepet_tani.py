"""Veri tanısı 10: POLHO sermayesi ve fiyatı. (birleştirilmez)"""
import pandas as pd
from src import genis_kur as gk, oranlar as orn

v = gk.Veri()
k = "POLHO"
x = v.hk[k].dropna()
print({str(t.date()): float(z) for t, z in x[x.index >= "2025-05-01"].iloc[::4].items()})
print("havuz", [str(t.date()) for t in v.ev if k in v.ev[t]])
print("isy", {orn._anahtar(q): round(c / 1e6, 1) for q, c in v._isy_sermaye(k).items() if q >= (2024, 4)})
print("kap", {a: (r["bil"]["sermaye"], round(r["bil"]["ozkaynak"] / 1e6)) for a, r in v.kap.items() if a.startswith("POLHO|202") and r.get("bil")})
# aynı türden: kabul edilen ama sonraki hiçbir raporun doğrulamadığı olaylar
for k in sorted({k for d in v.ev.values() for k in d}):
    s = v._sermaye_serisi(k)
    y = v.sermaye_yolu(k).dropna()
    for t, c in v.olaylar(k).items():
        i = y.index.searchsorted(t + pd.Timedelta(days=8))
        if i < len(y) and abs(y.iloc[i] / c - 1) < 0.001 and not any(abs(z / c - 1) < 0.01 for q, z in s.items() if v._donem_sonu(k, q) >= t - pd.Timedelta(days=100)):
            print(k, t.date(), round(c / 1e6, 1), {orn._anahtar(q): round(z / 1e6, 1) for q, z in s.items() if 0 <= (v._donem_sonu(k, q) - t).days < 300})
