"""Bugünkü sepet kuralının (canlı skor, 6 + 4, 1/10 pay) geniş sepet testindeki kıyas çizgisi. Yeniden yargılanmaz.

Zincir src/adil_kiyas_testi.py A ile aynı; değişen yalnız veri: o günkü piyasa değeri (genis_kur), ara dönem
bilançosunun birimi, enflasyon muhasebesi uygulamayanlarda düz rakam, ad değiştirenlerin çift kaydı.
Yaklaşıktır: puanın %20'si geçmişte ölçülemiyor (nötr), 2022 sonu-2023 bilançoları kaynağın sonradan yazdığı haliyle.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from src import adil_kiyas_testi as ak
from src import adil_test as at
from src import agirlik_testi as ag
from src import genis_kur as gk
from src import genis_veri as gv
from src import model_testi as mt
from src import nominal, tms29
from src import temel_skor as ts
from src import temel_test as tt
from src import toplam_getiri as tg
from src import veri_kopyasi as vk


def _deger(v, kalem, y, c):
    """Ara dönem bilançosu kendi gününün TL'sindedir; yalnız yıl sonu geri çevrilir (src/oranlar.kayit_birimi)."""
    s = v.get(kalem) or {}
    if s.get(tt.anahtar(y, c)) is None:
        return None
    if c != 4 or s.get("_nominal"):
        return float(s[tt.anahtar(y, c)])
    return tms29.kendi_biriminde(tt._seri(v, kalem), y, c, cekim=tt.ESKI_ARSIV_CEKIM)


def seri(v: gk.Veri, R_genis, nakit: pd.Series) -> pd.Series:
    paket = vk.al("model_fiyat", lambda: sys.exit("kopya yok"))[0]
    mali, _, harita = vk.al("model_mali", lambda: sys.exit("kopya yok"))[0]
    eski = set(gv.AD_DEGISTI)
    f = {k: x for k, x in paket["fiyatlar"].items() if len(x) and k not in eski}
    idx = paket["endeks"].index
    kap = pd.DataFrame({k: x["Close"] for k, x in f.items()}).reindex(idx)
    tut = pd.DataFrame({k: x["Close"] * x["Volume"] for k, x in f.items() if "Volume" in x}).reindex(index=idx, columns=kap.columns)
    ort = tut.rolling(26, min_periods=13).mean()
    kat = paket["katki"].reindex(index=idx, columns=kap.columns).fillna(0.0)
    verim, fo = kat.rolling(52, min_periods=1).sum(), mt.fiyat_olculeri(kap, paket["endeks"])
    m2 = {}
    for k, x in mali.items():
        g = x.get("_grup")
        if nominal.nominal_mi(k, g):
            x = {a: nominal.seriyi_duzelt(k, g, {**b, "_cekim": x.get("_cekim") or {}}, tt.ESKI_ARSIV_CEKIM)
                 if isinstance(b, dict) and not a.startswith("_") else b for a, b in x.items()}
        m2[k] = x
    onceki_ad: dict[str, list[str]] = {}
    for e in gv.AD_DEGISTI:
        onceki_ad.setdefault(gk.yeni_ad(e), []).append(e)

    def deger(k, t):
        for a in [k, *onceki_ad.get(k, [])]:
            if a in v.hk and t in v.hk.index and pd.notna(v.hk.at[t, a]):
                return v.piyasa_degeri(a, t)
        return None

    kurallar, asil = ts.kurallari_oku(), tt._deger
    son, secim = kap.ffill().iloc[-1], {}
    tt._deger = _deger
    try:
        for t in ag.karar_tarihleri(idx, pd.Timestamp("2016-04-08"), idx[-2]):
            e250, e100 = (at.likit_evren(ort, kap, t, n) for n in (mt.GENIS, mt.LIKIT))
            pay = {}
            for k in e250:
                d = deger(k, t)
                if d:
                    pay[k] = d * son[k] / kap.at[t, k]
            K = mt.kesit_skor(t, e250, m2, pay, kap, fo, verim, harita, kurallar)
            secim[t] = mt.sepet(K.loc[[k for k in e100 if k in K.index]], K["skor"], mt.ESIK_CANLI, mt.SEPET_CANLI, e100[:mt.LIKIT30])
    finally:
        tt._deger = asil
    n = nakit.reindex(idx).fillna(0.0)
    r = tg.toplam_getiri(ak.bosluklu_getiri(kap), kat)
    cik = {k: t for k, t in paket["cikislar"].items() if k not in eski}
    R = at.tutma_getirisi(r, {k: t for k, t in cik.items() if k in gv.BIRLESTI}, n, 0.0)
    b = {k: t for k, t in cik.items() if k not in gv.BIRLESTI and k in r}
    R[list(b)] = at.tutma_getirisi(r[list(b)], b, n, -0.30)
    s = at.portfoy(R, secim, n, 0.004)
    seri.hisse = float(np.mean([len(x) for x in secim.values()]))
    return s
