"""Oranlarda kullanılan rakamların KAP kontrolü (22.12.2026, Mustafa: "Hiçbir hatalı veri olmasın").

Oranlar İş Yatırım tablosundan hesaplanıyor (src/oranlar.py). Kaynak bazen konsolide olmayan raporu veriyor (EKGYO), bazen
tabloyu boş döndürüyor (AYGAZ, ALBTN). Burada aynı oranlar bir de şirketin KAP'taki finansal raporlarından, AYNI fonksiyonla
(oranlar.hesapla) hesaplanır ve satış, net kâr, FAVÖK, net borç, özkaynak karşılaştırılır.

Üç rapor yeter: son rapor (bu yıl ve geçen yıl aynı dönem), önceki yıl sonu raporu, geçen yılın aynı çeyreğinin raporu
(ROE'deki bir yıl önceki özkaynak ve reel büyüme için). Okunan özet bildirim numarasıyla saklanır, bir daha indirilmez.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from src import kap_bilanco as kb

KOK = Path(__file__).resolve().parent.parent
TUR = {kb.GENEL: "sanayi", kb.BANKA: "banka", kb.SIGORTA: "sigorta", kb.FINANSMAN: "finansman"}

# oranlar kalemi -> KAP özetindeki alan (kap_bilanco.AKIM / BAKIYE)
AKIM_ESLE = {"satis": "satis", "brut": "brut", "finans_brut": "finans_brut", "pazarlama": "pazarlama",
             "genel_yonetim": "genel_yonetim", "arge": "arge", "amortisman": "amortisman", "yat_gelir": "yat_gelir",
             "yat_gider": "yat_gider", "vergi_oncesi": "vergi_oncesi", "donem_kari": "net_toplam", "ana_net": "net",
             "cfo": "cfo", "fin_gelir": "fin_gelir", "fin_gider": "fin_gider", "vo_diger": "parasal", "spk_kar": "spk_kar"}
BAKIYE_ESLE = {"ozkaynak_ana": "ozkaynak", "ozkaynak": "ozkaynak_toplam", "nakit": "nakit", "fin_yatirim_kv": "fin_yatirim",
               "donen": "donen", "kvy": "kvy"}
BORC = ("borc_kv", "borc_uv_kv", "borc_uv")


# ---------------------------------------------------------------- KAP özetleri -> oranlar kalemleri

def _takvim(gun: str) -> tuple[int, int]:
    d = date.fromisoformat(gun)
    return d.year, (d.month + 2) // 3


def etiket(o: dict) -> tuple[int, int]:
    """Raporun İş Yatırım'daki çeyrek adı: hesap yılının başladığı yıl + kaçıncı çeyrek (yılı Mart'ta bitende takvimden kayık)."""
    return date.fromisoformat(o["baslangic"]).year, max(1, min(4, round(o["ay"] / 3)))


def nominal_mi(r: dict) -> bool | None:
    """KAP'a göre şirket rakamlarını TÜFE ile taşımıyor mu? Son rapordaki önceki yıl sonu özkaynağı yıl sonu raporundakiyle
    aynıysa evet, TÜFE oranı kadar büyükse hayır; ikisi de değilse ya da rapor yoksa None."""
    from src import tms29

    son, yil = r.get("son") or {}, r.get("yil") or {}
    if son.get("bicim") not in (None, kb.GENEL):
        return True
    a, b = (son.get("bil0") or {}).get("ozkaynak_toplam"), (yil.get("bil") or {}).get("ozkaynak_toplam")
    k = tms29.carpan(_takvim(son["bitis"]), _takvim(yil["bitis"])) if a and b else None
    if not k:
        return None
    oran = a / b
    return True if abs(oran - 1) < 0.004 else False if abs(oran / k - 1) < 0.004 else None


def kalemler(r: dict, nominal: bool) -> dict[str, dict[str, float]]:
    """{son, yil, gecen} özetleri -> oranlar.hesapla'nın beklediği {kalem: {'2026Q3': değer}}.

    Her rakam raporunun kendi TL'sindedir; TMS 29 uygulayanda önce son raporun TL'sine, oradan hesapla'nın o sütunda
    beklediği birime (tms29.kayit_birimi) çevrilir. TÜFE yoksa eski dönemler boş kalır."""
    from src import oranlar, tms29

    son = r["son"]
    L = etiket(son)
    out: dict[str, dict[str, float]] = {}

    def koy(q, kaynak, veri, akim):
        if not veri:
            return
        if nominal:
            k = 1.0
        else:
            a = tms29.carpan(_takvim(son["bitis"]), _takvim(kaynak["bitis"])) if kaynak is not son else 1.0
            birim = tms29.kayit_birimi(*q, son=L)
            b = tms29.carpan(L, birim) if birim != L else 1.0
            if not a or not b:
                return
            k = a / b
        ad = oranlar._anahtar(q)
        for kalem, alan in (AKIM_ESLE if akim else BAKIYE_ESLE).items():
            if veri.get(alan) is not None:
                out.setdefault(kalem, {}).setdefault(ad, veri[alan] * k)
        if not akim and son["bicim"] == kb.GENEL:
            out.setdefault("fin_borc", {}).setdefault(ad, sum(veri.get(x) or 0.0 for x in BORC) * k)

    once = lambda q: (q[0] - 1, q[1])
    koy(L, son, son["kum"], True)
    koy(L, son, son["bil"], False)
    koy(once(L), son, son["kum0"], True)
    if yil := r.get("yil"):
        Y = etiket(yil)
        koy(Y, yil, yil["kum"], True)
        koy(Y, yil, yil["bil"], False)
        koy(once(Y), yil, yil["kum0"], True)
    if gecen := r.get("gecen"):
        koy(once(L), gecen, gecen["bil"], False)
        koy(once(once(L)), gecen, gecen["kum0"], True)
    return out


def hesapla(r: dict, piyasa_degeri: float | None, sektor: str | None, nominal: bool | None = None) -> dict | None:
    """KAP raporlarından oranlar (oranlar.hesapla ile aynı tanımlar). Son rapor okunamadıysa None."""
    from src import oranlar

    if not r or not r.get("son"):
        return None
    n = nominal_mi(r) if nominal is None else nominal
    tur = TUR[r["son"]["bicim"]]
    return oranlar.hesapla(kalemler(r, bool(n)), tur, piyasa_degeri, sektor, nominal=bool(n))


# ---------------------------------------------------------------- KAP'tan alma

def raporlari_al(kod: str, onceki: dict | None = None, bildirimler=None, indir=None) -> dict | None:
    """Son, önceki yıl sonu ve geçen yılın aynı çeyreği. onceki: saklanan kayıt; son bildirim değişmediyse aynen döner.
    Bildirim listesi alınamazsa None (çağıran eldeki kaydı kullanır)."""
    from src import kap_sinyalleri as ks

    b = bildirimler if bildirimler is not None else ks.bildirimler(kod, limit=1000)
    fr = kb.finansal_raporlar(b)
    if not fr:
        return None
    if onceki and onceki.get("en_yeni") == fr[0]["no"] and onceki.get("son"):
        return onceki
    bellek: dict = {}

    def oku(no):
        if no not in bellek:
            bellek[no] = (indir or kb.indir)(no)
        return bellek[no]

    x = kb.topla(b, oku)
    out = {"en_yeni": fr[0]["no"], "no": x["no"], "tarih": x["tarih"].isoformat()[:10], "son": x["son"], "yil": x["yil"],
           "gecen": None}
    if x["son"]:
        d = date.fromisoformat(x["son"]["bitis"])
        bitis = date(d.year - 1, d.month, d.day if d.month != 2 else 28)
        for a in [f for f in fr if 10 <= (f["tarih"].date() - bitis).days <= 130][::-1][:kb.EN_COK + 1]:
            o = oku(a["no"])
            if o and o["bitis"] == bitis.isoformat() and o["nitelik"] == x["son"]["nitelik"]:
                out["gecen"] = o
                break
    return out


def dene(fn, kez: int = 4, bekle: float = 3.0):
    for i in range(kez):
        try:
            return fn()
        except Exception as e:
            son = e
            time.sleep(bekle * (i + 1))
    raise son
