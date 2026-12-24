"""KAP bildirim akışı: tüm BIST'in son bildirimleri, sabit kategorilerle.

    from src import kap_akisi
    kap_akisi.son(gun=3) -> [{kod, kodlar, sirket, tarih, saat, baslik, ozet, url, kategori}]

Kaynak KAP'ın bildirim sorgusu. 25.12.2026'ya kadar genel akış sayfası okunuyordu: yalnız o günün son bildirimlerini
veriyor, gece yarısından sonra boş kalıyordu; yedeği de yalnız BIST 100'ü tek tek soruyor, alınamayanı sessizce atlıyordu
(3 günde 587 bildirimin 422'si ekranda yoktu). Sorgu alınamazsa hata verilir: eksik liste tam gibi gösterilmez.
"""
from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
KAP_URL = "https://www.kap.org.tr/tr/Bildirim/{no}"
SINIR = 2000   # KAP bir sorguda en çok bu kadar bildirim verir, fazlasını söylemeden keser
SINIFLAR = ("ODA", "FR", "DG", "DUY")   # özel durum, finansal rapor, diğer, borsa ve düzenleyici duyuruları

DEVRE = "Devre kesici"   # 3 günde 800'den çok; ekranda ayrı tür olarak durur
KATEGORILER = ["Yeni iş ilişkisi", "Tedbir / VBTS", "Finansal rapor", "Temettü / sermaye", "Pay alım satım", DEVRE, "Diğer"]
_KURALLAR = [
    (DEVRE, ["pay bazında devre kesici"]),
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


def _hisse(kod: str) -> list[dict]:
    """Tek hissenin bildirimleri (telefon bildirimi). Hata da boş liste döner: çağıran boşu "alınamadı" saymalı."""
    import borsapy as bp
    try:
        df = bp.Ticker(kod).news
    except Exception:
        return []
    return [{"kod": kod, "sirket": "", "tarih_saat": str(r["Date"]), "baslik": r["Title"], "ozet": "",
             "url": r.get("URL")} for _, r in df.iterrows()]


def _sor(bas: date, bit: date, sinif: str = "", deneme: int = 3) -> list[dict]:
    """KAP bildirim sorgusu, iki gün dahil. Yanıt sınıra dayanırsa aralık (tek günde sınıf) bölünür; kesik liste dönmez."""
    import httpx

    from src.kap_denetimi import LISTE_URL, dene

    def al():
        r = httpx.post(LISTE_URL, timeout=15, headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                                                       "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                       json={"fromDate": bas.isoformat(), "toDate": bit.isoformat(), "mkkMemberOidList": [],
                             "disclosureClass": sinif, "subjectList": []})
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list):
            raise ValueError(f"beklenmeyen yanıt: {str(j)[:80]}")
        return j
    j = dene(al, kez=deneme, bekle=2)
    if len(j) < SINIR:
        return j
    time.sleep(0.5)   # aralıksız sorguda KAP bağlantıyı kapatıyor
    if bit > bas:
        orta = bas + (bit - bas) // 2
        return _sor(bas, orta, sinif, deneme) + _sor(orta + timedelta(days=1), bit, sinif, deneme)
    if not sinif:
        return [x for s in SINIFLAR for x in _sor(bas, bit, s, deneme)]
    raise ValueError(f"{bas:%d.%m.%Y} için bildirim sayısı KAP'ın sınırını aşıyor")


_HATA = {"an": 0.0}   # KAP kapalıyken her dokunuşta baştan denenip telefon bekletilmesin: 1 dakika hemen söylenir


def _kodlar(x: dict, alan: str) -> list[str]:
    return [k.strip().upper() for k in str(x.get(alan) or "").split(",") if k.strip()]


def son(gun: int = 3, paylar: set[str] | None = None, oncelik: set[str] | None = None) -> list[dict]:
    """Son `gun` günün bildirimleri, yeniden eskiye. KAP yanıt vermezse RuntimeError.

    paylar: verilirse yalnız bu hisselerin kendi bildirimleri ve bu hisselerle ilgili olanlar (ör. borsanın tedbir kararı).
    oncelik: birden çok kodu olan şirkette (ISATR, ISBTR, ISCTR) gösterilecek kod."""
    simdi = datetime.now(TR).replace(tzinfo=None)   # KAP saatleri Türkiye saati, sunucununki değil
    sinir = simdi - timedelta(days=gun)
    ileti = ("KAP şu an yanıt vermiyor. Eksik liste göstermemek için liste boş bırakıldı; birkaç dakika sonra yeniden açın.")
    if time.time() - _HATA["an"] < 60:
        raise RuntimeError(ileti)
    try:
        ham = _sor(sinir.date(), simdi.date())
    except Exception as e:
        _HATA["an"] = time.time()
        print(f"[uyari] KAP bildirim listesi: {type(e).__name__}: {e}", file=sys.stderr)
        raise RuntimeError(ileti) from e
    sonuc, gorulen = [], set()
    for x in ham:
        no = x["disclosureIndex"]
        kendi, ilgili = _kodlar(x, "stockCodes"), _kodlar(x, "relatedStocks")
        if paylar:
            kendi, ilgili = [k for k in kendi if k in paylar], [k for k in ilgili if k in paylar]
        if no in gorulen or not (kendi or ilgili):
            continue
        gorulen.add(no)
        if kendi:
            kod = next((k for k in kendi if k in (oncelik or ())), kendi[0])
        else:
            kod = ilgili[0] + (f" +{len(ilgili) - 1}" if len(ilgili) > 1 else "")
        b = _bicimle({"kod": kod, "sirket": str(x.get("kapTitle") or ""), "tarih_saat": str(x["publishDate"]),
                      "baslik": str(x.get("subject") or "").strip(), "ozet": str(x.get("summary") or "").strip(),
                      "url": KAP_URL.format(no=no)}, sinir)
        if b:
            sonuc.append({**b, "kodlar": list(dict.fromkeys(kendi + ilgili))})
    sonuc.sort(key=lambda b: b["_t"], reverse=True)
    for b in sonuc:
        b.pop("_t")
    return sonuc
