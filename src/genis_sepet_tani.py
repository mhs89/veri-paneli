"""Veri tanısı 7: bölünme günleri, düzeltilmemiş bölünme kaldı mı, uzak düşen kârların bileşenleri. (birleştirilmez)"""
import pandas as pd
from src import genis_kur as gk, oranlar as orn

v = gk.Veri()
print("---- borsadan çıkmışların bölünmeleri")
for x in v.bolunen:
    print("  ", x)
piy = v.k_gun.pct_change(fill_method=None).median(axis=1)
print("---- sermaye artmış, fiyat o oranda düşmüş, ama düzeltilmemiş")
hav = {k for d in v.ev.values() for k in d}
for k in sorted(hav):
    s, g = v._sermaye_serisi(k), v.k_gun[k].dropna()
    rel = g.pct_change() - piy.reindex(g.index)
    for a, b in zip(list(s), list(s)[1:]):
        e = s[a] / s[b] - 1
        if e > -0.09:
            continue
        w = rel[(rel.index > v._donem_sonu(k, a) - pd.Timedelta(days=75)) & (rel.index <= v._donem_sonu(k, b) + pd.Timedelta(days=100))]
        w = w[w < -0.115]
        for t, x in w.items():
            i = v.adim.index.searchsorted(t)
            if i < len(v.adim) and abs(v.adim[k].iloc[i] - 1) < 0.05:
                print("  ", k, t.date(), "günlük", round(float(x), 3), "beklenen", round(e, 3), "adım", round(float(v.adim[k].iloc[i]), 3))
print("---- günlük %25+ düşüş düzeltilmemiş")
for k in sorted(hav):
    g = v.k_gun[k].dropna().pct_change()
    for t, x in g[g < -0.22].items():
        i = v.adim.index.searchsorted(t)
        if i < len(v.adim) and abs(v.adim[k].iloc[i] - 1) < 0.05:
            print("  ", k, t.date(), round(float(x), 3))
print("---- uzak kârlar: KAP bu dönem/geçen yıl sütunu/yıl sonu | İşY aynıları")
m = lambda x: None if x is None else round(x / 1e6, 1)
gor = set()
for t in v.ev:
    for k in v.ev[t]:
        q = gk.gv.aciklanan(v.yayin(k), t)
        if q is None or (k, q) in gor or k in gk.PAY_GRUBU:
            continue
        gor.add((k, q))
        a, i = v._kap(k, q), v._isy(k, q)
        if a[0] is None or i[0] is None or abs(i[0] / a[0] - 1) <= 0.5:
            continue
        r, y = v.rapor(k, q), v.rapor(k, (q[0] - 1, 4))
        g = v.tablo(k)[0]
        z = [m(g["net"].get(gk.AN(x))) for x in (q, (q[0] - 1, q[1]), (q[0] - 1, 4))]
        print(f"{k}|{gk.AN(q)} {m(r['kum']['net'])}/{m((r.get('kum0') or {}).get('net'))}/{m(((y or {}).get('kum') or {}).get('net'))} | {z[0]}/{z[1]}/{z[2]} özk {m(a[1])}")
gk.kapi(v)
