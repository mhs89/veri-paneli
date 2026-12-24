import pickle
import pandas as pd
from src.giris_yollari_veri import DEPO
v = pickle.load(open(DEPO / "veri.pkl", "rb"))
for a, b in (("x100_f", "tv_x100"), ("sin_f", "tv_sin")):
    x, y = v[a]["2002":], v[b]["2002":]
    for k in (-1, 0, 1):
        z = pd.concat([x.pct_change(), y.pct_change().shift(k)], axis=1, join="inner").dropna()
        f = (z.iloc[:, 0] - z.iloc[:, 1]).abs() > 0.002
        print(a, "kaydırma", k, {int(t): round(100 * float(s)) for t, s in f.groupby(f.index.year).mean().items()})
    o = (x / y).dropna()
    print("düzey oranı", {int(t): (round(float(s.min()), 4), round(float(s.max()), 4)) for t, s in o.groupby(o.index.year)})
    e = x.index.symmetric_difference(y.index); e = e[(e >= "2008") & (e <= "2026-12-23")]
    print("yalnız birinde olan günler", len(e), [f"{t:%y%m%d}" for t in e[:15]])
print(pd.concat([v["x100_f"], v["tv_x100"], v["x100_g"]], axis=1)["2012-03-01":"2012-03-14"].to_string())
