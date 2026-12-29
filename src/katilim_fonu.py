"""Katılım para piyasası fonu (TEFAS): nakitte bekleyen paranın gerçek getirisi.

Kullanıcının kendi fon kodu `config/kurallar.yaml → getiri_varsayimlari.katilim_fon_kodu` ile girilir.
Girilmemişse ("otomatik") büyük katılım para piyasası fonlarından geçmişi en uzun olan kullanılır:
KTV (Kuveyt Türk), PPG (Albaraka), PPK (QNB), TLK (Aktif), TLV (Tera), XZQ (Ziraat). Faize girmezler (kullanıcı kuralı).
"""
from __future__ import annotations

import sys
import time

import pandas as pd

ADAYLAR = ["KTV", "PPG", "PPK", "TLK", "TLV", "XZQ"]


DENEME, BEKLE = 3, 5   # 29.12.2026: TEFAS uzun koşuda ilk isteği yanıtsız kesti (RemoteProtocolError), ikincisi geldi


def _gecmis(kod: str, baslangic: str) -> pd.Series | None:
    for i in range(DENEME):
        try:
            import borsapy as bp

            df = bp.Fund(kod).history(start=baslangic)
            if df is None or df.empty or "Price" not in df:
                return None
            s = pd.to_numeric(df["Price"], errors="coerce")
            s.index = pd.to_datetime(df.index).tz_localize(None)
            return s[s > 0].dropna().sort_index()   # TEFAS bazı günlerde 0 fiyat döndürüyor
        except Exception as e:
            print(f"[uyari] fon {kod} ({i + 1}/{DENEME}): {type(e).__name__}: {e}", file=sys.stderr)
            if i + 1 < DENEME:
                time.sleep(BEKLE * (i + 1))
    return None


def kodlar(ayar: str | list | None) -> list[str]:
    """Ayardan denenecek fon kodları: belirli kod(lar) ya da otomatik aday listesi."""
    if not ayar or ayar == "otomatik":
        return list(ADAYLAR)
    if isinstance(ayar, str):
        return [ayar.upper()]
    return [str(k).upper() for k in ayar]


def seri(ayar: str | list | None, baslangic: str, getir=_gecmis) -> tuple[str | None, pd.Series | None]:
    """(kod, günlük fiyat). Başlangıca en yakın başlayan (en uzun geçmişli) fon seçilir."""
    en_iyi: tuple[str | None, pd.Series | None] = (None, None)
    for kod in kodlar(ayar):
        s = getir(kod, baslangic)
        if s is None or len(s) < 20:
            continue
        if en_iyi[1] is None or s.index[0] < en_iyi[1].index[0]:
            en_iyi = (kod, s)
        if (s.index[0] - pd.Timestamp(baslangic)).days <= 30:
            break
    return en_iyi
