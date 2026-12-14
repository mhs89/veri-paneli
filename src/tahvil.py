"""Türkiye gösterge tahvil faizleri (2, 5, 10 yıllık) doviz.com/tahvil sayfasından.

borsapy'nin tahvil okuyucusu sayfa yapısı değişince boş döndü (14.12.2026, "Bond table not found"); bu modül
tablo kimliğine bağlı kalmadan satır metninden okur. Yalnız bilgi; puana girmez.

    from src import tahvil
    tahvil.oku()  -> {"2Y": (41.81, -0.217), "10Y": (37.44, -0.21)}   # (faiz %, günlük değişim puan)
"""
from __future__ import annotations

import re
import urllib.request

ADRES = "https://www.doviz.com/tahvil"
_SAYI = r"(-?\d{1,3}(?:\.\d{3})*(?:,\d+)?)"
_SATIR = re.compile(r"\b(2|5|10)\s*Y[ıi]ll[ıi]k[^0-9%-]{0,120}?" + _SAYI + r"\s*%?\s*\|?\s*%?\s*" + _SAYI, re.I)


def _sayi(metin: str) -> float:
    return float(metin.replace(".", "").replace(",", "."))


def ayristir(html: str) -> dict[str, tuple[float, float | None]]:
    """Sayfa metninden vade -> (faiz, günlük değişim puanı). Değişim sayfada yüzde verilir (faizin %'si)."""
    metin = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    metin = re.sub(r"<[^>]+>", " | ", metin)
    metin = re.sub(r"(\s*\|\s*)+", " | ", metin.replace("&nbsp;", " "))
    sonuc: dict[str, tuple[float, float | None]] = {}
    for m in _SATIR.finditer(metin):
        vade = f"{m.group(1)}Y"
        if vade in sonuc:
            continue
        faiz, yuzde = _sayi(m.group(2)), _sayi(m.group(3))
        if not 0 < faiz < 200:
            continue
        sonuc[vade] = (faiz, faiz * yuzde / 100 if abs(yuzde) < 50 else None)
    return sonuc


def oku(zaman_asimi: int = 12) -> dict[str, tuple[float, float | None]]:
    istek = urllib.request.Request(ADRES, headers={"User-Agent": "Mozilla/5.0 (veri-paneli)"})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as y:
        return ayristir(y.read().decode("utf-8", "ignore"))
