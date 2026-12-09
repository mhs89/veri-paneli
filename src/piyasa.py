"""Piyasa özeti: BIST 100, döviz, altın, petrol için son değer ve günlük değişim (uygulamanın üst şeridi)."""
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
    ("Brent petrol ($)", "Emtia", "fx", "BRENT"),
]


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
                # Kaynağın ons serisi tutarsız çıktı; gram altın ve dolardan türetilir
                g, u = seriler["gram-altin"], seriler["USD"]
                s = (g / u.reindex(g.index, method="ffill") * ONS_GRAM).dropna()
            else:
                s = seriler[kod] = _seri(kaynak, kod)
            r = satir(ad, grup, s)
            if r:
                sonuc.append(r)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
    return sonuc
