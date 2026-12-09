"""Hissenin sektöründe ne oluyor: sektör endeksinin gidişi, makro duyarlılıklar ve son KAP bildirimleri.

    from src import sektor_durumu
    sektor_durumu.ozet("THYAO") -> {"sektor", "endeks", "uyarilar": [{"tur": "olumlu|olumsuz|bilgi", "metin"}],
                                     "kap": [{"tarih", "baslik", "url", "etiket"}]}
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

from src import teknik
from src.evren import SEKTOR_ENDEKSLERI

KOK = Path(__file__).resolve().parent.parent

# KAP başlığında geçen anahtar sözcük -> (etiket, tür)
KAP_ETIKETLERI = [
    ("geri alım", "Pay geri alımı", "olumlu"), ("geri alın", "Pay geri alımı", "olumlu"),
    ("kar payı", "Temettü", "olumlu"), ("kâr payı", "Temettü", "olumlu"),
    ("yeni iş ilişkisi", "Yeni iş / sözleşme", "olumlu"), ("sözleşme", "Yeni iş / sözleşme", "olumlu"),
    ("ihale", "İhale", "bilgi"), ("bedelsiz", "Bedelsiz sermaye artırımı", "bilgi"),
    ("bedelli", "Bedelli sermaye artırımı", "olumsuz"), ("sermaye artırım", "Sermaye artırımı", "bilgi"),
    ("finansal rapor", "Finansal rapor", "bilgi"), ("dava", "Dava", "olumsuz"), ("ceza", "Ceza", "olumsuz"),
    ("iflas", "İflas / konkordato", "olumsuz"), ("konkordato", "İflas / konkordato", "olumsuz"),
    ("pay satış", "Ortak pay satışı", "olumsuz"), ("ortaklık yapısı", "Ortaklık değişikliği", "bilgi"),
    ("devralma", "Birleşme / devralma", "bilgi"), ("birleşme", "Birleşme / devralma", "bilgi"),
    ("kredi derecelendirme", "Kredi notu", "bilgi"), ("yatırım teşvik", "Yatırım teşviki", "olumlu"),
]


def kap_etiketi(baslik: str) -> tuple[str, str] | None:
    b = (baslik or "").lower()
    for anahtar, etiket, tur in KAP_ETIKETLERI:
        if anahtar in b:
            return etiket, tur
    return None


def endeks_uyarilari(sektor_k: pd.Series, xu100_k: pd.Series, sektor_adi: str) -> list[dict]:
    """Sektör endeksinin trendi ve BIST 100'e göre gidişi (haftalık kapanışlar)."""
    u = []
    s, x = sektor_k.dropna(), xu100_k.reindex(sektor_k.index).ffill()
    if len(s) < 45:
        return u
    ema40 = teknik.ema(s, 40)
    if s.iloc[-1] < ema40.iloc[-1] and ema40.iloc[-1] < ema40.iloc[-5]:
        u.append({"tur": "olumsuz", "metin": f"{sektor_adi} endeksi düşüş trendinde (40 haftalık ortalamanın altında, ortalama düşüyor)."})
    elif s.iloc[-1] > ema40.iloc[-1] and ema40.iloc[-1] > ema40.iloc[-5]:
        u.append({"tur": "olumlu", "metin": f"{sektor_adi} endeksi yükseliş trendinde."})
    for hafta, ad in [(4, "son 1 ayda"), (13, "son 3 ayda")]:
        fark = (s.iloc[-1] / s.iloc[-1 - hafta]) - (x.iloc[-1] / x.iloc[-1 - hafta])
        if fark <= -0.05:
            u.append({"tur": "olumsuz", "metin": f"{sektor_adi} endeksi {ad} BIST 100'ün %{abs(fark)*100:.0f} gerisinde."})
        elif fark >= 0.05:
            u.append({"tur": "olumlu", "metin": f"{sektor_adi} endeksi {ad} BIST 100'ü %{fark*100:.0f} geçti."})
    return u


@lru_cache(maxsize=1)
def _sektor_haritasi() -> dict[str, str]:
    from src.evren import sektor_haritasi
    return sektor_haritasi()


def sektor_bul(kod: str) -> tuple[str | None, str | None]:
    """Hissenin sektör grubu ve sektör endeksi kodu."""
    ad = _sektor_haritasi().get(kod.upper())
    if not ad:
        return None, None
    endeks = next((e for e, a in SEKTOR_ENDEKSLERI.items() if a == ad), None)
    return ad, endeks


def duyarliliklar(sektor_adi: str | None) -> list[str]:
    ayar = yaml.safe_load((KOK / "config" / "makro.yaml").read_text(encoding="utf-8")) or {}
    return list((ayar.get("sektor_duyarliligi") or {}).get(sektor_adi or "", []))


@lru_cache(maxsize=64)
def _haftalik_endeks(kod: str) -> pd.Series:
    from src import veri
    return teknik.haftaliga_cevir(veri.endeks_gecmisi(kod, "2y"))["Close"]


def kap_bildirimleri(kod: str, gun: int = 30) -> list[dict]:
    import borsapy as bp
    try:
        df = bp.Ticker(kod).news
    except Exception as e:
        print(f"[uyari] {kod} KAP: {e}", file=sys.stderr)
        return []
    sinir = datetime.now() - timedelta(days=gun)
    sonuc = []
    for _, r in df.iterrows():
        try:
            t = datetime.strptime(str(r["Date"])[:19], "%d.%m.%Y %H:%M:%S")
        except ValueError:
            continue
        if t < sinir:
            continue
        et = kap_etiketi(r["Title"])
        sonuc.append({"tarih": t.strftime("%d.%m.%Y"), "baslik": r["Title"], "url": r.get("URL"),
                      "etiket": et[0] if et else None, "tur": et[1] if et else "bilgi"})
    return sonuc


def ozet(kod: str, kap: bool = True) -> dict:
    sektor, endeks = sektor_bul(kod)
    uyarilar: list[dict] = []
    if endeks:
        try:
            uyarilar += endeks_uyarilari(_haftalik_endeks(endeks), _haftalik_endeks("XU100"), sektor)
        except Exception as e:
            print(f"[uyari] {endeks}: {e}", file=sys.stderr)
    uyarilar += [{"tur": "bilgi", "metin": d} for d in duyarliliklar(sektor)]
    bildirimler = kap_bildirimleri(kod) if kap else []
    for b in bildirimler:
        if b["etiket"] and b["tur"] != "bilgi":
            uyarilar.append({"tur": b["tur"], "metin": f"KAP {b['tarih']}: {b['etiket']} ({b['baslik']})"})
    return {"sektor": sektor, "endeks": endeks, "uyarilar": uyarilar, "kap": bildirimler}


def puan_hesapla(uyarilar: list[dict]) -> float:
    """Sektör endeksi uyarılarından 1-5 arası görünüm puanı: nötr 3, her olumlu +0,75, her olumsuz −0,75."""
    p = 3.0 + 0.75 * sum(u["tur"] == "olumlu" for u in uyarilar) - 0.75 * sum(u["tur"] == "olumsuz" for u in uyarilar)
    return max(1.0, min(5.0, p))


def sektor_puani(kod: str) -> tuple[str | None, float | None, list[dict]]:
    """Hissenin sektör grubu, sektör görünüm puanı (1-5) ve gerekçeleri. Sektör endeksi yoksa puan None."""
    sektor, endeks = sektor_bul(kod)
    if not endeks:
        return sektor, None, []
    u = endeks_uyarilari(_haftalik_endeks(endeks), _haftalik_endeks("XU100"), sektor)
    return sektor, puan_hesapla(u), u
