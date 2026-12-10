"""Piyasa özeti: BIST 100, döviz, altın, gümüş, petrol için son değer ve günlük değişim (uygulamanın üst şeridi)."""
from __future__ import annotations

import sys

import pandas as pd

ONS_GRAM = 31.1035
KALEMLER = [  # (ad, grup, kaynak, kod)
    ("BIST 100", "Borsa", "endeks", "XU100"),
    ("Dolar/TL", "Döviz", "fx", "USD"),
    ("Euro/TL", "Döviz", "fx", "EUR"),
    ("Gram altın", "Emtia", "fx", "gram-altin"),
    ("Ons altın ($)", "Emtia", "turet", "ons"),
    ("Gram gümüş", "Emtia", "fx", "gram-gumus"),
    ("Ons gümüş ($)", "Emtia", "turet", "ons-gumus"),   # XAG/USD
    ("Brent petrol ($)", "Emtia", "fx", "BRENT"),
]


TURET_KAYNAK = {"ons": "gram-altin", "ons-gumus": "gram-gumus"}  # türetilen ons ($) -> gram (TL) kaynağı


def ons_turet(gram_tl: pd.Series, usd_tl: pd.Series) -> pd.Series:
    """Ons ($) = gram fiyatı (TL) / dolar (TL) × 31,1035. Altın ve gümüş için aynı formül."""
    return (gram_tl / usd_tl.reindex(gram_tl.index, method="ffill") * ONS_GRAM).dropna()


def _seri(kaynak: str, kod: str) -> pd.Series:
    import borsapy as bp
    nesne = bp.Index(kod) if kaynak == "endeks" else bp.FX(kod)
    df = nesne.history(period="5d")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df["Close"].dropna()


def satir(ad: str, grup: str, seri: pd.Series) -> dict | None:
    s = seri.dropna()
    if s.empty:
        return None
    return {"ad": ad, "grup": grup, "deger": float(s.iloc[-1]),
            "degisim_gun": float(s.iloc[-1] / s.iloc[-2] - 1) if len(s) >= 2 else None,
            "zaman": s.index[-1].to_pydatetime()}


def ozet() -> list[dict]:
    seriler: dict[str, pd.Series] = {}
    sonuc = []
    for ad, grup, kaynak, kod in KALEMLER:
        try:
            if kaynak == "turet":
                # Kaynağın ons serisi tutarsız çıktı; gram fiyat (TL) ve dolardan türetilir
                s = ons_turet(seriler[TURET_KAYNAK[kod]], seriler["USD"])
            else:
                s = seriler[kod] = _seri(kaynak, kod)
            r = satir(ad, grup, s)
            if r:
                sonuc.append(r)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
    return sonuc
