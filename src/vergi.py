"""Vergi (stopaj) varsayımları: getiriler vergi sonrası net karşılaştırılır.

Gerçek kişi, tam mükellef yatırımcı için (config/kurallar.yaml → vergi):
- Katılım / para piyasası / kira sertifikası fonu (hisse yoğun olmayan TEFAS fonları): kazançtan %17,5 stopaj
  (GVK geçici 67, Karar 11107, 27.03.2026). Stopaj fon satılırken kazanç üzerinden kesilir; testlerde her dönemin
  fon getirisi (1 - oran) ile çarpılarak yaklaşık uygulanır.
- BIST'te işlem gören hisse alım-satım kazancı: %0 stopaj.
- Hisse temettüsü: %15 stopaj (şirket keserek öder). Testler ve takip temettü hariç fiyat getirisiyle çalışır;
  temettü eklenirse net (1 - oran) eklenmelidir.
- Gram altın (fiziki / banka altın hesabı): stopaj yok.
Oranlar mevzuatla değişebilir; güncel tutulmalı.
"""
from __future__ import annotations

import pandas as pd

VARSAYILAN = {"fon_stopaj": 0.175, "hisse_alim_satim": 0.0, "temettu_stopaj": 0.15, "altin": 0.0}


def oranlar() -> dict:
    try:
        from src import temel_skor

        return {**VARSAYILAN, **(temel_skor.kurallari_oku().get("vergi") or {})}
    except Exception:
        return dict(VARSAYILAN)


def fon_orani() -> float:
    return float(oranlar()["fon_stopaj"])


def net_getiri(r, oran: float | None = None):
    """Kazançtan stopaj: getiri × (1 − oran). Seri ya da sayı."""
    oran = fon_orani() if oran is None else oran
    return r * (1 - oran)


def net_seri(fiyat: pd.Series, oran: float | None = None) -> pd.Series:
    """Fiyat serisini vergi sonrası değere çevirir: her günün getirisi (1 − oran) ile çarpılıp birikir."""
    oran = fon_orani() if oran is None else oran
    s = fiyat.dropna()
    if s.empty or oran == 0:
        return fiyat
    g = s.pct_change(fill_method=None).fillna(0.0) * (1 - oran)
    return (1 + g).cumprod() * float(s.iloc[0])
