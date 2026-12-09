"""Getiri potansiyeli ve kurum önerileriyle karşılaştırma."""
from __future__ import annotations

import sys
from datetime import date

import pandas as pd


def potansiyel_hesapla(m: dict, varsayim: dict, stop_mesafesi: float = 0.10) -> dict:
    """Nominal ve reel potansiyel, katılım fonuna göre fazla getiri, risk/ödül oranı."""
    nom = m.get("hedef_potansiyel")
    if nom is None:
        return {"pot_nominal": None, "pot_reel": None, "fona_gore": None, "risk_odul": None}
    reel = (1 + nom) / (1 + varsayim["enflasyon_12ay"]) - 1
    return {
        "pot_nominal": nom,
        "pot_reel": reel,
        "fona_gore": (1 + nom) / (1 + varsayim["katilim_fonu_12ay"]) - 1,
        "risk_odul": nom / stop_mesafesi if stop_mesafesi else None,
    }


def kurum_konsensusu(m: dict) -> str | None:
    al, tut, sat = m.get("kurum_al"), m.get("kurum_tut"), m.get("kurum_sat")
    if al is None:
        return {"AL": "AL", "TUT": "TUT", "SAT": "SAT"}.get((m.get("isyatirim_oneri") or "").upper())
    toplam = al + (tut or 0) + (sat or 0)
    if not toplam:
        return None
    if al / toplam >= 0.6:
        return "AL"
    if (sat or 0) / toplam >= 0.4:
        return "SAT"
    return "TUT"


def kurumla_uyum(skor: float | None, konsensus: str | None) -> str:
    """Bizim skorumuzun kurum görüşüyle aynı yönde olup olmadığı."""
    if skor is None or konsensus is None:
        return "–"
    bizim = "AL" if skor >= 3.5 else ("SAT" if skor <= 2.5 else "TUT")
    if bizim == konsensus:
        return "Uyumlu"
    if {bizim, konsensus} == {"AL", "SAT"}:
        return "Ters"
    return "Kısmen"


def fon_getirisi_12ay(fon_kodu: str) -> float | None:
    """TEFAS'tan (borsapy Fund) fonun son 12 aylık gerçekleşen getirisi."""
    import sys
    from datetime import date, timedelta

    try:
        import borsapy as bp
        df = bp.Fund(fon_kodu).history(start=(date.today() - timedelta(days=372)).isoformat())
        fiyat = df["Price"].dropna().sort_index()
        if len(fiyat) < 2:
            return None
        return float(fiyat.iloc[-1] / fiyat.iloc[0] - 1)
    except Exception as e:
        print(f"[uyari] fon {fon_kodu}: {e}", file=sys.stderr)
        return None


def varsayimlari_guncelle(varsayim: dict) -> dict:
    """Fon kodu girilmişse katılım fonu getirisini TEFAS'taki gerçek 12 aylık getiriyle değiştirir."""
    v = dict(varsayim)
    ayar = v.get("katilim_fon_kodu")
    if ayar:
        from src import katilim_fonu
        for kod in katilim_fonu.kodlar(ayar):
            g = fon_getirisi_12ay(kod)
            if g is not None:
                from src import vergi
                oran = vergi.fon_orani()
                v["katilim_fonu_12ay_brut"] = g
                v["katilim_fonu_12ay"] = vergi.net_getiri(g, oran)
                v["katilim_fonu_kaynak"] = f"TEFAS {kod}, son 12 ay, %{oran*100:.1f} stopaj sonrası (brüt %{g*100:.1f})"
                break
    v.setdefault("katilim_fonu_kaynak", "varsayım")
    v.setdefault("enflasyon_kaynak", "varsayım (kurallar.yaml)")
    gercek = son_yillik_tufe()
    if gercek is not None and gercek > v.get("enflasyon_12ay", 0):
        # İhtiyat: son açıklanan yıllık TÜFE varsayımdan yüksekse o kullanılır
        v["enflasyon_12ay"] = gercek
        v["enflasyon_kaynak"] = "TÜİK son yıllık TÜFE"
    return v


def aylik_tufe(baslangic: str | None = None) -> pd.Series | None:
    """Açıklanmış aylık TÜFE (oran), indeks ayın ilk günü. Alınamazsa None."""
    try:
        import borsapy as bp

        df = bp.Inflation().tufe(start=baslangic)
        s = pd.to_numeric(df["MonthlyInflation"], errors="coerce") / 100
        s.index = pd.to_datetime(df.index).to_period("M").to_timestamp()
        return s.dropna().sort_index()
    except Exception as e:
        print(f"[uyari] aylık TÜFE: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def donem_enflasyonu(alim: date, bugun: date, tahmini_yillik: float | None,
                     aylik: pd.Series | None = None) -> float | None:
    """Alım gününden bugüne gerçekleşen TÜFE: açıklanmış aylar gerçek veriyle, henüz açıklanmamış
    aylar tahmini yıllık oranla; alım ve son ay gün oranında. Hiç veri yoksa None."""
    if aylik is None and tahmini_yillik is None:
        return None
    if bugun <= alim:
        return 0.0
    tahmin_aylik = (1 + tahmini_yillik) ** (1 / 12) - 1 if tahmini_yillik is not None else None
    toplam = 1.0
    ay = pd.Timestamp(alim.year, alim.month, 1)
    son = pd.Timestamp(bugun.year, bugun.month, 1)
    while ay <= son:
        sonraki = ay + pd.offsets.MonthBegin(1)
        bas, bit = max(pd.Timestamp(alim), ay), min(pd.Timestamp(bugun), sonraki)
        oran = (bit - bas).days / (sonraki - ay).days
        r = aylik.get(ay) if aylik is not None else None
        if r is None or pd.isna(r):
            r = tahmin_aylik
        if r is None:
            return None
        toplam *= (1 + float(r)) ** oran
        ay = sonraki
    return toplam - 1


def son_yillik_tufe() -> float | None:
    """Son açıklanan yıllık TÜFE (oran). Alınamazsa None."""
    try:
        import borsapy as bp

        son = bp.Inflation().latest("tufe")
        y = son.get("yearly_inflation") or son.get("YearlyInflation")
        return float(y) / 100 if y is not None else None
    except Exception:
        return None
