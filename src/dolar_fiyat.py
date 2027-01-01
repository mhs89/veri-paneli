"""Hissenin dolar fiyatı, verinin yettiği en uzun geçmişle (02.01.2027). Mustafa: "acaba dolar bazlı mı kontrol etseydik", "Evet, şimdi ekle".

Yalnız bilgi: puana, listelere, sepete girmez. Dolarda ucuz olmak tek başına alım nedeni değildir: 15.12.2026 testinde iyi
puanlı hisseler arasında dolarda en ucuz olanlar rastgele seçimden ayrılmadı (DURUM.md).

Fiyat: TradingView günlük kapanışı, bölünme ve bedelsize göre düzeltilmiş (veri.kurumsal_islem_duzelt ikinci kontrol), temettü
dahil değil. Kur: aynı günün dolar/TL kapanışı (piyasa.fx_gecmis). Haftanın son kapanışı çizilir.
"""
from __future__ import annotations

import pandas as pd

BAS = "2005-01-01"          # altı sıfır bu gün atıldı; öncesi ayrı para birimi
KUR_BOSLUK = 7              # gün: bundan eski kurla çevrilmez
EN_AZ_HAFTA = 156           # üç yıldan kısa geçmişte "kendi geçmişine göre" denmez
ALT_PAY, UST_PAY = 0.20, 0.80     # haftaların bu payı bugünden ucuzsa: düşük / yüksek


def fiyat(kod: str) -> pd.DataFrame:
    """Günlük OHLCV, 2005'ten (ya da halka arzdan) beri."""
    import borsapy as bp

    from src import veri
    return veri.kurumsal_islem_duzelt(veri._standartlastir(bp.Ticker(kod).history(start=BAS, interval="1d")), kod)


def kur() -> pd.Series:
    from src import piyasa
    return piyasa.fx_gecmis("USD", baslangic=BAS)


def seri(tl: pd.Series, usd: pd.Series, bas: str | None = None) -> pd.DataFrame:
    """Haftalık (tarih, tl, kur, dolar); tarih o haftanın son işlem günüdür."""
    tl = pd.to_numeric(tl, errors="coerce").dropna()
    tl = tl[(tl > 0) & (tl.index >= pd.Timestamp(bas or BAS))].sort_index()
    usd = pd.to_numeric(usd, errors="coerce").dropna()
    usd = usd[usd > 0].sort_index()
    if tl.empty or usd.empty:
        return pd.DataFrame(columns=["tarih", "tl", "kur", "dolar"])
    d = pd.merge_asof(tl.rename("tl").rename_axis("tarih").reset_index(), usd.rename("kur").rename_axis("tarih").reset_index(),
                      on="tarih", tolerance=pd.Timedelta(days=KUR_BOSLUK)).dropna()
    d["dolar"] = d["tl"] / d["kur"]
    return d.groupby(d["tarih"].dt.to_period("W-SUN")).tail(1).reset_index(drop=True)
