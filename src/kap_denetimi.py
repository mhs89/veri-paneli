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
from datetime import date, timedelta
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

LISTE_URL = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
PENCERE = 3            # gün; KAP bir sorguda en çok 2000 bildirim veriyor (yoğun günde 650)
GERIYE = 500           # gün: geçen yılın aynı çeyreği ve önceki yıl sonu


def dene(fn, kez: int = 5, bekle: float = 3.0):
    """KAP arada bağlantıyı kapatıyor: aralığı açarak yeniden dener, son hatayı yükseltir."""
    for i in range(kez):
        try:
            return fn()
        except Exception as e:
            son = e
            if i < kez - 1:
                time.sleep(bekle * (i + 1))
    raise son


def _liste_sor(bas: date, bit: date) -> list[dict]:
    import httpx

    from src import kap_anlasma as ka

    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers={**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json",
                                                       "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                       json={"fromDate": bas.isoformat(), "toDate": bit.isoformat(), "mkkMemberOidList": [],
                             "disclosureClass": "FR", "subjectList": []})
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list):
            raise ValueError(f"KAP listesi beklenmeyen yanıt: {str(j)[:80]}")
        return j
    j = dene(al)
    if len(j) >= 2000 and bit > bas:
        orta = bas + (bit - bas) // 2
        return _liste_sor(bas, orta) + _liste_sor(orta + timedelta(days=1), bit)
    return j


def liste_guncelle(liste: dict, bas: date, bit: date, sor=_liste_sor) -> dict:
    """Bütün şirketlerin "Finansal Rapor" bildirimleri: {kod: {no: [yıl, çeyrek, yayın günü]}}. Eldekine eklenir."""
    a = bas
    while a <= bit:
        b = min(a + timedelta(days=PENCERE - 1), bit)
        for x in sor(a, b):
            if str(x.get("subject") or "").strip().lower() != kb.BASLIK or not x.get("stockCodes"):
                continue
            g = str(x.get("publishDate") or "")[:10].split(".")
            for kod in str(x["stockCodes"]).replace(" ", "").split(","):
                liste.setdefault(kod, {})[str(x["disclosureIndex"])] = [x.get("year"), x.get("period"), "-".join(g[::-1])]
        a = b + timedelta(days=1)
    return liste


def _duzelt(o: dict | None) -> dict | None:
    """Raporun kendi içindeki boşluklar: ana ortaklık satırı 0/boş ama toplam doluysa ve azınlık yoksa toplam alınır; ana
    ortaklık özkaynağı ayrı verilmeyen formatta (finansman) toplamdan azınlık düşülür."""
    for d in ("kum", "kum0", "ceyrek", "ceyrek0"):
        a = (o or {}).get(d)
        if a and not a.get("net") and a.get("net_toplam"):
            b = o.get("bil") or {}
            a["net"] = a["net_toplam"] if abs(b.get("azinlik") or 0) < 0.01 * abs(b.get("ozkaynak_toplam") or 1) else None
    for d in ("bil", "bil0"):
        b = (o or {}).get(d)
        if b and b.get("azinlik") and b.get("ozkaynak") == b.get("ozkaynak_toplam"):
            b["ozkaynak"] = b["ozkaynak_toplam"] - b["azinlik"]
    return o


def _olcekle(o: dict, k: float) -> dict:
    return {a: ({x: (v * k if v is not None else None) for x, v in d.items()} if isinstance(d, dict) else d) for a, d in o.items()}


def rapor_sec(raporlar: dict, indir) -> dict | None:
    """Bir şirketin bildirimlerinden {no, tarih, son, yil, gecen}. raporlar: liste_guncelle'nin o koddaki kaydı.
    Aynı dönem için birden çok rapor varsa konsolide olan, aynı nitelikte ise en yenisi (düzeltilmiş rapor) alınır."""
    donem: dict = {}
    for no, (y, c, gun) in raporlar.items():
        if y and c:
            donem.setdefault((int(y), int(c)), []).append((gun, int(no)))
    if not donem:
        return None

    def bul(q, nitelik=None, bitis=None):
        ilk = None
        for gun, no in sorted(donem.get(q, []), reverse=True)[:kb.EN_COK + 1]:
            o = _duzelt(indir(str(no)))
            if o is None or (bitis and o["bitis"] != bitis) or (nitelik and o["nitelik"] != nitelik):
                continue
            if nitelik or o["nitelik"] == "Konsolide":
                return str(no), gun, o
            ilk = ilk or (str(no), gun, o)
        return ilk

    q = max(donem)
    x = bul(q)
    if x is None:
        return {"donem": list(q), "no": str(max(donem[q])[1]), "tarih": max(donem[q])[0], "son": None, "yil": None, "gecen": None}
    no, gun, son = x
    d = date.fromisoformat(son["bitis"])
    once = date(d.year - 1, d.month, 29 if (d.month, d.year % 4) == (2, 1) else min(d.day, 28) if d.month == 2 else d.day).isoformat()
    yil = bul((q[0] - 1, 4), son["nitelik"], son["bil0_tarih"])
    gecen = bul((q[0] - 1, q[1]), son["nitelik"], once) if q[1] != 4 else yil
    yil, gecen = (z[2] if z else None for z in (yil, gecen))
    a, b = ((son.get("bil0") or {}).get("ozkaynak_toplam"), ((yil or {}).get("bil") or {}).get("ozkaynak_toplam"))
    if a and b and 500 < a / b < 2000:   # VAKFN 2025 raporu "bin TL" yerine "TL" diye yüklenmiş: rakamlar 1000 kat küçük
        yil = _olcekle(yil, 1000.0)
        gecen = yil if q[1] == 4 else gecen
    return {"donem": list(q), "no": no, "tarih": gun, "son": son, "yil": yil, "gecen": gecen}
