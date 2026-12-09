"""KAP bildirim akışı: tüm BIST'in son bildirimleri, sabit kategorilerle.

    from src import kap_akisi
    kap_akisi.son(gun=3) -> [{kod, sirket, tarih, saat, baslik, ozet, url, kategori}]

Önce KAP'ın genel bildirim sorgu sayfası denenir; alınamazsa verilen (veya BIST 100) hisseler tek tek sorgulanır.
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

KATEGORILER = ["Yeni iş ilişkisi", "Tedbir / VBTS", "Finansal rapor", "Temettü / sermaye", "Pay alım satım", "Diğer"]
_KURALLAR = [
    ("Tedbir / VBTS", ["tedbir", "vbts", "brüt takas", "kredili işlem", "açığa satış", "işlem yasağı", "devre kesici"]),
    ("Yeni iş ilişkisi", ["yeni iş ilişkisi", "sözleşme", "ihale", "sipariş", "iş ilişkisi"]),
    ("Finansal rapor", ["finansal rapor", "faaliyet raporu", "finansal tablo", "bağımsız denetim"]),
    ("Temettü / sermaye", ["kar payı", "kâr payı", "temettü", "sermaye artırım", "bedelsiz", "bedelli", "sermaye azaltım"]),
    ("Pay alım satım", ["pay alım satım", "geri alım", "geri alın", "payların satışı", "pay satış", "ortaklık yapısı"]),
]


def _kucuk(metin: str) -> str:
    return metin.replace("İ", "i").replace("I", "ı").lower()


def kategori(baslik: str, ozet: str = "") -> str:
    m = _kucuk(f"{baslik} {ozet}")
    for ad, anahtarlar in _KURALLAR:
        if any(a in m for a in anahtarlar):
            return ad
    return "Diğer"


def _alan(parca: str, ad: str) -> str | None:
    """Hem düz JSON ("ad":"değer") hem kaçışlı (\\"ad\\":\\"değer\\") biçimi okur."""
    m = re.search(ad + r'\\*"\s*:\s*\\*"(.*?)\\*"', parca)
    return m.group(1) if m else None


def ayristir(metin: str) -> list[dict]:
    """KAP sayfasına gömülü (Next.js) veriden bildirimleri çıkarır."""
    kayitlar = []
    bas = [m.start() for m in re.finditer(r'publishDate\\*"', metin)]
    for i, b in enumerate(bas):
        tarih = _alan(metin[b:b + 60], "publishDate")
        no = re.search(r'disclosureIndex\\*"\s*:\s*(\d+)', metin[b:b + 3000])
        if not (tarih and no):
            continue
        # Kaydın kendi nesnesi: publishDate'ten önceki son "{" ile sonraki ilk "}" arası
        ac = metin.rfind("{", max(0, b - 3000), b)
        kapa = metin.find("}", b)
        nesne = metin[ac if ac >= 0 else max(0, b - 1500): kapa if kapa >= 0 else b + 3000]

        def oku(ad):
            return _alan(nesne, ad)

        baslik = oku("title")
        if not baslik:
            continue

        kod = oku("stockCodes") or oku("stockCode") or ""
        kayitlar.append({
            "kod": kod.split(",")[0].strip(), "sirket": oku("kapTitle") or oku("companyTitle") or "",
            "tarih_saat": tarih, "baslik": baslik, "ozet": oku("summary") or "",
            "url": f"https://www.kap.org.tr/tr/Bildirim/{no.group(1)}",
        })
    return kayitlar


def _bicimle(k: dict, sinir: datetime) -> dict | None:
    try:
        t = datetime.strptime(k["tarih_saat"][:19], "%d.%m.%Y %H:%M:%S")
    except ValueError:
        return None
    if t < sinir:
        return None
    return {"kod": k["kod"], "sirket": k["sirket"], "tarih": t.strftime("%d.%m.%Y"), "saat": t.strftime("%H:%M"),
            "baslik": k["baslik"], "ozet": k["ozet"], "url": k["url"], "kategori": kategori(k["baslik"], k["ozet"]),
            "_t": t}


def _genel() -> list[dict]:
    import httpx
    r = httpx.get("https://www.kap.org.tr/tr/bildirim-sorgu-sonuc", timeout=20,
                  headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True)
    r.raise_for_status()
    return ayristir(r.text)


def _hisse(kod: str) -> list[dict]:
    import borsapy as bp
    try:
        df = bp.Ticker(kod).news
    except Exception:
        return []
    return [{"kod": kod, "sirket": "", "tarih_saat": str(r["Date"]), "baslik": r["Title"], "ozet": "",
             "url": r.get("URL")} for _, r in df.iterrows()]


def son(gun: int = 3, kodlar: list[str] | None = None) -> list[dict]:
    sinir = datetime.now() - timedelta(days=gun)
    ham: list[dict] = []
    if not kodlar:
        try:
            ham = [k for k in _genel() if k["kod"]]
        except Exception as e:
            print(f"[uyari] KAP genel akış: {type(e).__name__}: {e}", file=sys.stderr)
    if not ham:
        if not kodlar:
            from src.evren import endeks_uyeleri
            kodlar = sorted(endeks_uyeleri("XU100"))
        with ThreadPoolExecutor(max_workers=8) as havuz:
            for liste in havuz.map(_hisse, kodlar):
                ham += liste
    sonuc = [b for b in (_bicimle(k, sinir) for k in ham) if b]
    sonuc.sort(key=lambda x: x["_t"], reverse=True)
    for b in sonuc:
        b.pop("_t")
    return sonuc
