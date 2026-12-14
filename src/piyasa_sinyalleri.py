"""Özet'teki "Piyasa sinyalleri (yalnız bilgi)" bölümü (Mustafa, 14.12.2026).

BIST 100 günlük kapanışından EMA 20/50, 40 haftalık ortalamaya uzaklık, RSI 14 ve MACD yönü.
Bunlar dağılımı ve seçimi değiştirmez; testlerde giriş zamanını güvenilir biçimde seçmediler.
"""
from __future__ import annotations

import pandas as pd

from src import teknik

ALT_SATIR = "Bu sinyaller dağılımı değiştirmez; testlerde giriş zamanını güvenilir biçimde seçmediler."


def _yuzde(x: float) -> str:
    return f"%{x * 100:+.1f}".replace(".", ",")


def _sayi(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def sinyaller(endeks_gunluk: pd.DataFrame | None) -> list[dict] | None:
    """Her satır: ad, deger (metin), aciklama, test. Veri yetmezse None."""
    if endeks_gunluk is None or "Close" not in endeks_gunluk or len(endeks_gunluk) < 60:
        return None
    k = pd.to_numeric(endeks_gunluk["Close"], errors="coerce").dropna()
    if len(k) < 60:
        return None
    son = float(k.iloc[-1])
    e20, e50 = teknik.ema(k, 20), teknik.ema(k, 50)
    a, b = float(e20.iloc[-1]), float(e50.iloc[-1])
    ust = "EMA 20 üstte" if a > b else "EMA 50 üstte"
    satirlar = [{
        "ad": "EMA 20 / EMA 50 (günlük)",
        "deger": f"{_sayi(a)} / {_sayi(b)}, {ust}, fark {_yuzde(a / b - 1)}",
        "aciklama": "EMA 20, EMA 50'yi yukarı keserse kısa vadeli yükseliş, aşağı keserse kısa vadeli düşüş "
                    "işareti sayılır.",
        "test": "Test edilmedi.",
    }]
    h = teknik.haftaliga_cevir(endeks_gunluk)["Close"]
    ort = teknik.ortalama_40h(h, 40).iloc[-1] if len(h) >= 40 else float("nan")
    if pd.notna(ort):
        satirlar.append({
            "ad": "40 haftalık ortalamaya uzaklık",
            "deger": f"{_yuzde(son / float(ort) - 1)} (ortalama {_sayi(float(ort))})",
            "aciklama": "Endeks bu ortalamanın üstündeyse uzun vadeli yön yukarı, altındaysa aşağı kabul edilir.",
            "test": "Eski piyasa kapısı rastgele zamanlamanın %36'sında kaldı; dolar bazlı 10 aylık çıkış %33'ünde.",
        })
    r = teknik.rsi(k, 14, olcek="fark").iloc[-1]
    if pd.notna(r):
        durum = "aşırı alım bölgesi" if r >= 70 else "aşırı satım bölgesi" if r <= 30 else "orta bölge"
        satirlar.append({
            "ad": "RSI 14",
            "deger": f"{float(r):.0f} ({durum})".replace(".", ","),
            "aciklama": "70 üstü son günlerde yükselişin hızlı olduğunu, 30 altı düşüşün hızlı olduğunu gösterir.",
            "test": "Endeks için test edilmedi; hisse kuralında yüzde ölçeği kötüleştirdi.",
        })
    macd = teknik.ema(k, 12) - teknik.ema(k, 26)
    sinyal = macd.ewm(span=9, adjust=False).mean()
    m, s = float(macd.iloc[-1]), float(sinyal.iloc[-1])
    yon = "yukarı (MACD sinyal çizgisinin üstünde)" if m > s else "aşağı (MACD sinyal çizgisinin altında)"
    satirlar.append({
        "ad": "MACD (12, 26, 9)",
        "deger": yon,
        "aciklama": "MACD sinyal çizgisini yukarı keserse ivme artıyor, aşağı keserse ivme azalıyor demektir.",
        "test": "Test edilmedi.",
    })
    return satirlar
