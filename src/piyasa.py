"""Piyasa özeti: BIST 100, döviz, altın, gümüş, petrol için son değer ve günlük değişim (uygulamanın üst şeridi)."""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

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


def gecmis_onbellegini_bosalt(varliklar) -> int:
    """borsapy'nin döviz/maden geçmişi için tuttuğu 1 saatlik önbelleği bu varlıklar için boşaltır.

    Özet kutuları günlük seriyi (bugünün çubuğu gün içinde değişir) borsapy'den alıyor; borsapy aynı günün
    serisini 1 saat saklıyordu, uygulamanın kendi önbelleğiyle birlikte kutular 75 dakikaya kadar eski
    kalabiliyordu (11.12.2026). Silinen kayıt sayısını döndürür; hata olursa 0."""
    try:
        from borsapy.cache import get_cache

        onbellek = get_cache()
        varliklar = set(varliklar)
        onekler = ("canlidoviz:history:", "dovizcom:history:", "canlidoviz:current:", "dovizcom:current:")
        with onbellek._lock:
            silinecek = [k for k in onbellek._store
                         if k.startswith(onekler) and k.split(":")[2] in varliklar]
            for k in silinecek:
                del onbellek._store[k]
        return len(silinecek)
    except Exception:
        return 0


def ozet(endeks: pd.Series | None = None) -> list[dict]:
    """Kutuların son değeri ve günlük değişimi. Kalemler aynı anda istenir (önceden sırayla, ~8 istek).

    endeks verilirse BIST 100 için yeniden istek atılmaz: Özet'teki kapı kutusuyla aynı seri kullanılır,
    iki kutu aynı anda farklı BIST 100 değeri göstermez."""
    gercek = [(ad, grup, kaynak, kod) for ad, grup, kaynak, kod in KALEMLER if kaynak != "turet"]
    gecmis_onbellegini_bosalt(kod for _, _, kaynak, kod in gercek if kaynak == "fx")

    def al(kalem):
        ad, _, kaynak, kod = kalem
        if kod == "XU100" and endeks is not None and not endeks.dropna().empty:
            return kod, endeks.dropna()
        try:
            return kod, _seri(kaynak, kod)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=len(gercek), thread_name_prefix="piyasa") as havuz:
        seriler = {kod: s for kod, s in havuz.map(al, gercek) if s is not None}
    sonuc = []
    for ad, grup, kaynak, kod in KALEMLER:
        try:
            if kaynak == "turet":
                # Kaynağın ons serisi tutarsız çıktı; gram fiyat (TL) ve dolardan türetilir
                s = ons_turet(seriler[TURET_KAYNAK[kod]], seriler["USD"])
            elif kod in seriler:
                s = seriler[kod]
            else:
                continue
            r = satir(ad, grup, s)
            if r:
                sonuc.append(r)
        except Exception as e:
            print(f"[uyari] piyasa {ad}: {type(e).__name__}: {e}", file=sys.stderr)
    return sonuc
