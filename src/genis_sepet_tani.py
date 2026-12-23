"""Geniş sepet testi, veri tanısı 2: bülten evreni, ad değişiklikleri, tablo satırları, seriler. (birleştirilmez)"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from src import adil_test as at
from src import evren_gecmisi as eg
from src import veri_kopyasi as vk


def dene(ad, f):
    try:
        print(ad, f())
    except Exception as e:
        print(ad, "HATA", type(e).__name__, str(e)[:200])


def main():
    paket, _ = vk.al("model_fiyat", lambda: sys.exit("kopya yok"))
    fiy = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    a = eg.arsiv_oku()
    a = a[a["tarih"] <= "2026-12-18"]
    k = a.pivot_table(index="tarih", columns="kod", values="kapanis", aggfunc="last")
    v = a.pivot_table(index="tarih", columns="kod", values="tutar", aggfunc="sum")
    hk, hv = k.resample("W-FRI").last(), v.resample("W-FRI").sum(min_count=1)
    ort = hv.rolling(26, min_periods=13).mean()
    idx = hk.index
    print("Bülten hafta", len(idx), "günlük gün/yıl", k.groupby(k.index.year).size().to_dict())
    aylar = at.dengeleme_tarihleri(idx, pd.Timestamp("2016-03-25"), idx[-1], aylar=(1, 4, 7, 10))
    ev = {t: at.likit_evren(ort, hk, t, 100) for t in aylar}
    hep = sorted({x for s in ev.values() for x in s})
    print("karar", len(aylar), aylar[0].date(), aylar[-1].date(), "ad", len(hep), "ilk günkü sayı", len(ev[aylar[0]]))
    print("kopyada fiyatı olmayan:", [x for x in hep if x not in fiy])
    ktut = pd.DataFrame({x: g["Close"] * g["Volume"] for x, g in fiy.items()}).rolling(26, min_periods=13).mean()
    kkap = pd.DataFrame({x: g["Close"] for x, g in fiy.items()})
    ort_kesisim = []
    for t in aylar[::4]:
        if t in ktut.index:
            e2 = at.likit_evren(ktut, kkap, t, 100)
            ort_kesisim.append((str(t.date()), len(set(e2) & set(ev[t])), sorted(set(e2) - set(ev[t]))[:8], sorted(set(ev[t]) - set(e2))[:8]))
    print("kopya evreni ile ortak:", *ort_kesisim, sep="\n  ")
    ilk, son = k.apply(lambda s: s.first_valid_index()), k.apply(lambda s: s.last_valid_index())
    print("\n== Bülteni biten likit adlar ve ardından başlayan kodlar")
    for x in hep:
        if son[x] < k.index[-1] - pd.Timedelta(days=15):
            p = k.at[son[x], x]
            ad = [(y, str(ilk[y].date()), round(float(k.at[ilk[y], y] / p), 3)) for y in k.columns
                  if pd.Timedelta(days=-1) <= ilk[y] - son[x] <= pd.Timedelta(days=12)]
            tv = [y for y, _, _ in ad if y in fiy and fiy[y].index[0] < ilk[y] - pd.Timedelta(days=60)]
            print(x, son[x].date(), round(float(p), 2), "kopyada", x in fiy, "| sonra:", ad[:8], "| geçmişi eski:", tv)

    print("\n== Sermaye olayları (çıkanlar)")
    import borsapy as bp
    for x in ("ANACM", "SODA", "KIPA", "GUBRF", "HEKTS", "KOZAL", "TRALT"):
        dene(x, lambda: bp.Ticker(x).splits.head(6).to_dict("index"))
    print("\n== Finans tabloları satırları")
    from borsapy._providers.isyatirim import get_isyatirim_provider
    p = get_isyatirim_provider()
    for x in ("ISCTR", "ALBRK", "AKGRT", "TURSG", "ISFIN", "ANHYT"):
        for g in ("UFRS_K", "UFRS", "XI_29K"):
            def f():
                df = p._fetch_financial_table(symbol=x, table_name="GELIR_TABLOSU", financial_group=g, periods=[(2017, 12), (2020, 6), (2022, 12), (2025, 9)])
                m = [i for i in df.index if any(z in str(i).lower().replace("i̇", "i").replace("ı", "i") for z in ("ödenmiş sermaye", "özkaynak", "özsermaye", "net dönem kar", "grubun kar", "azinlik", "ana ortak", "dönem net kar"))]
                return [(str(i).strip()[:50], [None if pd.isna(z) else round(float(z) / 1e6) for z in np.atleast_2d(df.loc[i].values)[0]]) for i in m][:16], list(df.columns)
            dene(f"{x} {g}", f)
    print("\n== Seriler")
    from src import fonlar, katilim_fonu
    dene("XU030 TR", lambda: (lambda s: (type(s).__name__, str(s.dropna().index[0]), str(s.dropna().index[-1]), len(s)))(fonlar.endeks_serisi("XU030", "2015-12-01")))
    dene("KTV", lambda: (lambda s: (s[0] if isinstance(s, tuple) else None, str((s[1] if isinstance(s, tuple) else s).dropna().index[0])))(katilim_fonu.seri("KTV", "2010-01-01")))
    dene("evds", lambda: (lambda d: (list(d.columns), len(d), d.iloc[[0, -1], 0].tolist()))(pd.read_csv("data/faiz_evds.csv")))
    print("\n== KAP listesi")
    from src import kap_denetimi as kd
    for b, s in ((date(2016, 5, 1), date(2016, 5, 10)), (date(2020, 3, 1), date(2020, 3, 6)), (date(2024, 5, 1), date(2024, 5, 10))):
        dene(str(b), lambda: (lambda l: (len(l), {q: l[q] for q in ("THYAO", "SODA", "GARAN", "ASELS") if q in l}))(kd.liste_guncelle({}, b, s)))


if __name__ == "__main__":
    main()
