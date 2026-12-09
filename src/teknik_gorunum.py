"""Teknik görünüm (bilgi ekranı): osilatörler ve hareketli ortalamalar için AL / NÖTR / SAT sayımı.

Yaygın kullanılan basit kurallar uygulanır; tarama skorunu veya alım kararını ETKİLEMEZ.

    from src import teknik_gorunum as tg
    tg.hesapla(gunluk_df)  # Open/High/Low/Close sütunlu günlük veri, en az ~120 gün
    -> {"osilatorler": [...], "ortalamalar": [...], "sayim": {"AL": n, "NÖTR": n, "SAT": n},
        "puan": -1..1, "genel": "Güçlü sat" | "Sat" | "Nötr" | "Al" | "Güçlü al"}
"""
from __future__ import annotations

import math

import pandas as pd

from src.teknik import ema, rsi

AL, NOTR, SAT = "AL", "NÖTR", "SAT"
ORTALAMA_PERIYOTLARI = (10, 20, 30, 50, 100)


def cci(df: pd.DataFrame, periyot: int = 20) -> pd.Series:
    tipik = (df["High"] + df["Low"] + df["Close"]) / 3
    ort = tipik.rolling(periyot).mean()
    sapma = tipik.rolling(periyot).apply(lambda x: (abs(x - x.mean())).mean(), raw=True)
    return (tipik - ort) / (0.015 * sapma)


def macd(kapanis: pd.Series, hizli: int = 12, yavas: int = 26, sinyal: int = 9) -> tuple[pd.Series, pd.Series]:
    cizgi = ema(kapanis, hizli) - ema(kapanis, yavas)
    return cizgi, cizgi.ewm(span=sinyal, adjust=False, min_periods=sinyal).mean()


def adx(df: pd.DataFrame, periyot: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Wilder ADX, +DI, -DI."""
    yukari = df["High"].diff()
    asagi = -df["Low"].diff()
    arti_dm = yukari.where((yukari > asagi) & (yukari > 0), 0.0)
    eksi_dm = asagi.where((asagi > yukari) & (asagi > 0), 0.0)
    onceki = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - onceki).abs(), (df["Low"] - onceki).abs()], axis=1).max(axis=1)
    w = dict(alpha=1 / periyot, adjust=False, min_periods=periyot)
    atr_ = tr.ewm(**w).mean()
    arti_di = 100 * arti_dm.ewm(**w).mean() / atr_
    eksi_di = 100 * eksi_dm.ewm(**w).mean() / atr_
    dx = 100 * (arti_di - eksi_di).abs() / (arti_di + eksi_di)
    return dx.ewm(**w).mean(), arti_di, eksi_di


def _son(seri: pd.Series) -> float | None:
    s = seri.dropna()
    if s.empty:
        return None
    v = float(s.iloc[-1])
    return None if math.isnan(v) or math.isinf(v) else v


def hesapla(gunluk: pd.DataFrame) -> dict:
    df = gunluk.dropna(subset=["Close"]).copy()
    for c in ("High", "Low"):
        if c not in df:
            df[c] = df["Close"]
    k = df["Close"]
    fiyat = float(k.iloc[-1])

    osil = []

    r = _son(rsi(k, 14))
    osil.append({"ad": "RSI (14)", "deger": r,
                 "aksiyon": None if r is None else (AL if r < 30 else SAT if r > 70 else NOTR)})

    c = _son(cci(df, 20))
    osil.append({"ad": "CCI (20)", "deger": c,
                 "aksiyon": None if c is None else (AL if c < -100 else SAT if c > 100 else NOTR)})

    m, s = macd(k)
    mv, sv = _son(m), _son(s)
    osil.append({"ad": "MACD (12, 26)", "deger": mv,
                 "aksiyon": None if mv is None or sv is None else (AL if mv > sv else SAT)})

    mom = _son(k - k.shift(10))
    osil.append({"ad": "Momentum (10)", "deger": mom,
                 "aksiyon": None if mom is None else (AL if mom > 0 else SAT if mom < 0 else NOTR)})

    a, pdi, mdi = adx(df, 14)
    av, pv, mv_ = _son(a), _son(pdi), _son(mdi)
    if av is None or pv is None or mv_ is None:
        adx_aks = None
    elif av < 25:
        adx_aks = NOTR  # trend zayıf
    else:
        adx_aks = AL if pv > mv_ else SAT
    osil.append({"ad": "ADX (14)", "deger": av, "aksiyon": adx_aks})

    ortalamalar = []
    for p in ORTALAMA_PERIYOTLARI:
        for tur, seri in (("Basit", k.rolling(p).mean()), ("Üssel", ema(k, p))):
            v = _son(seri) if len(k) >= p else None
            ortalamalar.append({"ad": f"{tur} ort. ({p})", "deger": v,
                                "aksiyon": None if v is None else (AL if fiyat > v else SAT if fiyat < v else NOTR)})

    hepsi = [x["aksiyon"] for x in osil + ortalamalar if x["aksiyon"]]
    sayim = {AL: hepsi.count(AL), NOTR: hepsi.count(NOTR), SAT: hepsi.count(SAT)}
    puan = (sayim[AL] - sayim[SAT]) / len(hepsi) if hepsi else 0.0
    return {"fiyat": fiyat, "osilatorler": osil, "ortalamalar": ortalamalar, "sayim": sayim,
            "puan": puan, "genel": genel_etiket(puan) if hepsi else "Veri yok"}


def genel_etiket(puan: float) -> str:
    if puan <= -0.5:
        return "Güçlü sat"
    if puan <= -0.1:
        return "Sat"
    if puan < 0.1:
        return "Nötr"
    if puan < 0.5:
        return "Al"
    return "Güçlü al"
