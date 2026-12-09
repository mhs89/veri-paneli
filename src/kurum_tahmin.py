"""Aracı kurum hedeflerinin özeti (arayüz için): ortalama / en yüksek / en düşük hedef, AL-TUT-SAT grubu.

Veri `src.kurum_raporlari.liste(kod)["raporlar"]` listesinden gelir; burada yalnızca özetlenir.
"""
from __future__ import annotations

from datetime import datetime


ONERI_GRUPLARI = {
    "AL": ("al", "endeksin üzerinde", "endeks üstü", "endeks üzeri", "endeksin üstünde", "güçlü al", "outperform",
           "overweight", "buy", "ekle", "pozitif"),
    "SAT": ("sat", "endeksin altında", "endeks altı", "underperform", "underweight", "sell", "azalt", "negatif"),
    "TUT": ("tut", "nötr", "notr", "endekse paralel", "endeksle paralel", "market perform", "hold", "neutral"),
}
ONERI_RENK = {"AL": ("#1f9d55", "rgba(31,157,85,.15)"), "TUT": ("#8a8f98", "rgba(138,143,152,.15)"),
              "SAT": ("#d64545", "rgba(214,69,69,.15)"), "–": ("#8a8f98", "rgba(138,143,152,.10)")}


def oneri_grubu(oneri) -> str:
    """Kurumların farklı ifadelerini AL / TUT / SAT'a indirger; tanınmazsa '–'.

    Kısa ifadeler (al, sat, tut, buy...) tam kelime olarak, uzun ifadeler metin içinde aranır.
    SAT ve TUT önce bakılır ki "endeksin altında" gibi ifadeler AL'a düşmesin.
    """
    o = normalize_tr(str(oneri or ""))
    if not o:
        return "–"
    kelimeler = set(o.replace("/", " ").replace("-", " ").split())
    for grup in ("SAT", "TUT", "AL"):
        for k in ONERI_GRUPLARI[grup]:
            k = normalize_tr(k)
            if (k in o) if " " in k or len(k) > 4 else (k in kelimeler):
                return grup
    return "–"


def normalize_tr(m: str) -> str:
    return m.replace("İ", "i").replace("I", "ı").lower().strip()


def _tarih_coz(t) -> datetime | None:
    if hasattr(t, "year"):
        return datetime(t.year, t.month, t.day)
    for bicim in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(str(t).strip()[:10], bicim)
        except (ValueError, TypeError):
            continue
    return None


def tahmin_ozeti(raporlar: list[dict], fiyat: float | None, gun: int = 92, bugun: datetime | None = None) -> dict:
    """Son `gun` gündeki kurum hedefleri: ortalama / en yüksek / en düşük, satır başına potansiyel getiri.

    Tarihi okunamayan satırlar dönem dışı sayılmaz (dahil edilir); dönemde hiç rapor yoksa tümü kullanılır.
    """
    bugun = bugun or datetime.now()
    satirlar = []
    for r in raporlar:
        hedef = r.get("hedef")
        if not isinstance(hedef, (int, float)) or hedef <= 0:
            continue
        t = _tarih_coz(r.get("tarih"))
        satirlar.append({"kurum": r.get("kurum") or "–", "tarih": t, "tarih_metni": t.strftime("%d.%m.%Y") if t else (r.get("tarih") or "–"),
                         "oneri": r.get("oneri") or "", "grup": oneri_grubu(r.get("oneri")), "hedef": float(hedef),
                         "potansiyel": (hedef / fiyat - 1) if fiyat else None, "link": r.get("link")})
    donemdekiler = [x for x in satirlar if x["tarih"] is None or (bugun - x["tarih"]).days <= gun]
    tum_donem = not donemdekiler
    secilen = sorted(satirlar if tum_donem else donemdekiler,
                     key=lambda x: x["tarih"] or datetime.min, reverse=True)
    hedefler = [x["hedef"] for x in secilen]
    sayac = {g: sum(1 for x in secilen if x["grup"] == g) for g in ("AL", "TUT", "SAT")}
    return {"satirlar": secilen, "n": len(secilen), "tum_donem": tum_donem, "sayac": sayac,
            "ort": sum(hedefler) / len(hedefler) if hedefler else None,
            "en_yuksek": max(hedefler) if hedefler else None, "en_dusuk": min(hedefler) if hedefler else None}
