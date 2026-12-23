"""Veri tanısı 6: fiyatı bölünmemiş sermaye artışları, KZBGY sütunları, iki kaynağın uzak düştüğü raporların iç tutarlılığı. (birleştirilmez)"""
import httpx
import pandas as pd
from src import genis_kur as gk, genis_veri as gv, kap_anlasma as ka, kap_bilanco as kb, oranlar as orn

v = gk.Veri()
piy = v.k_gun.pct_change(fill_method=None).median(axis=1)
hav = {k for d in v.ev.values() for k in d}
print("---- fiyatı bölünmemiş, olay tablosunda olmayan artış: kod dönem oran beklenen | piyasaya göre en sert üç gün")
for k in v.kodlar:
    s = v._sermaye_serisi(k)
    qs = list(s)
    g = v.k_gun[k].dropna()
    rel = g.pct_change() - piy.reindex(g.index)
    for a, b in zip(qs, qs[1:]):
        r = s[b] / s[a]
        if r < 1.03:
            continue
        x0, x1 = v._donem_sonu(k, a) - pd.Timedelta(days=60), v._donem_sonu(k, b) + pd.Timedelta(days=3)
        if x1 < pd.Timestamp("2015-12-15") or x0 > pd.Timestamp("2026-12-10"):
            continue
        if any(x0 - pd.Timedelta(days=60) <= t <= x1 + pd.Timedelta(days=30) for t in v.olaylar(k)):
            continue
        ad = v.adim[k][(v.adim.index >= x0) & (v.adim.index <= x1 + pd.Timedelta(days=90))]
        if (ad < 0.95).any():
            continue
        w = rel[(rel.index > x0) & (rel.index <= x1)].nsmallest(3)
        print(f"{k} {orn._anahtar(b)} {s[a]/1e6:.0f}->{s[b]/1e6:.0f} {1/r-1:+.3f} | " + ", ".join(f"{t.date()} {z:+.3f}" for t, z in w.items()) + ("" if v.f["duz"].get(gk.yeni_ad(k)) is not None else "  (serisi yok)"))
print("---- KZBGY")
for q in ((2025, 2), (2024, 2), (2024, 4)):
    r = v.rapor("KZBGY", q)
    if not r:
        print(q, "yok"); continue
    print(q, r["no"], r.get("nitelik"), r.get("kum"), r.get("kum0"))
    x = kb.ayristir(httpx.get(kb.URL.format(no=r["no"]), headers=ka.BASLIK, timeout=30, follow_redirects=True).text)
    for rol, t in x["tablolar"].items():
        for alan, d in t["satirlar"].items():
            if "ProfitLoss" in alan and ("Parent" in alan or alan.endswith("ProfitLoss")):
                print("   ", rol, t["sutunlar"], alan, d)
print("---- uzak düşenlerin iç tutarlılığı: bu raporun geçen yıl sütunu, geçen yılın kendi raporu (aynı TL'ye çevrilmiş)")
sat = []
for a, r in v.kap.items():
    k, q = a.split("|")
    q = orn._q(q)
    e = v.rapor(k, (q[0] - 1, q[1]))
    if not e or not r.get("kum0") or not e.get("kum"):
        continue
    c = 1.0
    if r["bitis"] >= "2024-01-01" and r["bicim"] == kb.GENEL:
        c = gk.tms29.carpan(gk.kd._takvim(r["bitis"]), gk.kd._takvim(e["bitis"])) or 1.0
    o = (r.get("bil") or {}).get("ozkaynak")
    sat.append((k, a, r["kum0"]["net"] * v._kat(k, q, r), e["kum"]["net"] * c * v._kat(k, (q[0] - 1, q[1]), e), (o or 0) * v._kat(k, q, r)))
d = pd.DataFrame(sat, columns=["k", "a", "x", "y", "oz"])
f = (d["x"] - d["y"]).abs() / d["oz"].abs()
print("rapor", len(d), "fark özkaynağın %1'inden az", round(float((f <= 0.01).mean()), 3), "%5'inden çok", int((f > 0.05).sum()))
for i in f[f > 0.05].sort_values(ascending=False).index[:60]:
    print("  ", d.at[i, "a"], f"{d.at[i,'x']/1e6:.0f} / {d.at[i,'y']/1e6:.0f} oz {d.at[i,'oz']/1e6:.0f}")
gk.kapi(v)
