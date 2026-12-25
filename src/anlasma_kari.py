"""Yeni anlaşmanın tahmini brüt kârı: tutar × şirketin brüt kâr oranı (25.12.2026, Mustafa "Şimdi yap").

YALNIZ BİLGİ: puan, takip listesi, sepet değişmez. Şirketler KAP'ta işin kârını yazmaz; bu, işin şirketin son dönemdeki
işleri kadar kazandıracağı varsayımıdır. Oran bir yıl içinde çok oynayabildiği için tek rakam yanıltabilir: son 12 ay, bu yıl
ve önceki tam yıl oranları birbirinden belirgin ayrıysa en düşük ve en yüksek birlikte verilir (Alcatel: %6 ile %16).

Rakamlar yalnız şirketin KAP finansal raporundan (kap_denetimi deposu, her sabah yenilenir). Şüphede sayı yazılmaz, nedeni yazılır.

    from src import anlasma_kari as ak
    ak.oranlar(["ALCTL"])          -> {"ALCTL": {alt, ust, ana, bu_yil, onceki_yil, kisa_ay, zarar, zarar_ay, bitis} ya da {neden, ...}}
    ak.tahmin(903.9e6, o["ALCTL"]) -> (alt TL, üst TL)
"""
from __future__ import annotations

from datetime import date

from src import kap_bilanco as kb, kap_denetimi as kd

FINANS = "finans şirketi, brüt kâr yazmaz"
RAPOR_YOK = "KAP bilançosu okunamadı"
YENI_RAPOR = "yeni bilançosu henüz okunmadı"
ESKI = "bilançosu eski"
BRUT_YOK = "bilançosunda satış ya da brüt kâr yok"
YIL_YOK = "son 1 yılı tamamlanmıyor"
ZARARINA = "satışı maliyetini karşılamıyor"
OYNAK = "kâr oranı aşırı oynak"
KONTROL = "bilanço rakamları kontrolden geçmedi"

AZAMI_GUN = 230          # son raporun bitişinden bu kadar gün geçtiyse yeni bilanço gelmiş olmalıydı
ARALIK_PUAN = 0.03       # oranlar 3 puandan VE oranın beşte birinden fazla ayrılıyorsa tek rakam yerine aralık
ARALIK_PAY = 0.20
ASIRI = 0.50             # oranlar 50 puandan fazla ayrılıyorsa aralık da bir şey söylemez
_ESAS = ("finans_brut", "pazarlama", "genel_yonetim", "arge", "diger_gelir", "diger_gider")


def _oran(satis: float | None, brut: float | None) -> float | None:
    """Brüt kâr / satış. Satış sıfır ya da eksiyse, brüt kâr satıştan büyükse (okuma hatası) None."""
    if satis is None or brut is None or satis <= 0 or brut > satis:
        return None
    return brut / satis


def _esas(d: dict) -> float | None:
    """Esas faaliyet kârı (KAP tanımı: diğer faaliyet gelir ve giderleri dahil). Gider satırları raporda eksi yazılır."""
    return None if d.get("brut") is None else d["brut"] + sum(d.get(a) or 0.0 for a in _ESAS)


def _yil_carpani(r: dict) -> float | None:
    """Yıl sonu raporunun TL'sini son raporun TL'sine çeviren çarpan. Enflasyon muhasebesi uygulamayanda 1."""
    a = ((r["son"].get("bil0") or {}).get("ozkaynak_toplam"), ((r.get("yil") or {}).get("bil") or {}).get("ozkaynak_toplam"))
    if all(a) and abs(a[0] / a[1] - 1) < 0.0005:
        return 1.0
    return 1.0 if kd.nominal_mi(r) else kd._yil_carpani(r)


def _on_iki_ay(r: dict) -> dict[str, float] | None:
    """Son 12 ayın satışı, brüt kârı ve esas faaliyet kârı, son raporun TL'siyle: bu yıl + önceki tam yıl − önceki yılın aynı dönemi."""
    son, yil = r["son"], r.get("yil")
    uc = lambda d: {"satis": d.get("satis"), "brut": d.get("brut"), "esas": _esas(d)}
    a = uc(son["kum"])
    if son["ay"] == 12:
        return a
    if not yil or yil.get("ay") != 12 or not yil.get("kum") or not son.get("kum0"):
        return None
    k, b, c = _yil_carpani(r), uc(yil["kum"]), uc(son["kum0"])
    if not k or any(v is None for d in (a, b, c) for v in d.values()):
        return None
    o = {x: a[x] + b[x] * k - c[x] for x in a}
    return o if o["satis"] > a["satis"] else None      # arada kalan aylara satış düşmüyorsa raporlar birbirine bağlanmıyor


def hesapla(r: dict | None, bugun: date | None = None) -> dict:
    """Bir şirketin KAP raporlarından (kap_denetimi.rapor_sec) brüt kâr oranları ve zarar durumu; hesaplanamazsa {neden}."""
    son = (r or {}).get("son")
    if not son or not son.get("kum"):
        return {"neden": RAPOR_YOK}
    if son["bicim"] != kb.GENEL:
        return {"neden": FINANS}
    if ((bugun or date.today()) - date.fromisoformat(son["bitis"])).days > AZAMI_GUN:
        return {"neden": ESKI}
    s12, e = _on_iki_ay(r), _esas(son["kum"])
    zarar, ay = (e, son["ay"]) if (e or 0) < 0 else (s12["esas"], 12) if s12 and s12["esas"] < 0 else (None, None)
    z = {"zarar": zarar, "zarar_ay": ay, "bitis": son["bitis"]}
    bu = _oran(son["kum"].get("satis"), son["kum"].get("brut"))
    if bu is None:
        return {"neden": BRUT_YOK, **z}
    ana = _oran(s12["satis"], s12["brut"]) if s12 else None
    # Yeni halka açılanın önceki yıl raporu KAP'ta yoktur: bu yıl ile geçen yılın aynı ayları, ekranda "9 ay" diye yazar
    kisa = ana is None and r.get("yil") is None and son["ay"] >= 6
    y = (son.get("kum0") if son["ay"] == 12 or kisa else (r.get("yil") or {}).get("kum")) or {}
    onceki = _oran(y.get("satis"), y.get("brut"))
    if kisa and onceki is not None:
        ana = bu
    if ana is None:
        return {"neden": YIL_YOK, **z}
    hepsi = [x for x in (ana, bu, onceki) if x is not None]
    alt, ust = min(hepsi), max(hepsi)
    if ana <= 0:             # son dönemde zararına satıyor: tutarı eksi oranla çarpmak bu iş için bir şey söylemez
        return {"neden": ZARARINA, **z}
    if ust - alt > ASIRI:
        return {"neden": OYNAK, **z}
    if ust - alt <= max(ARALIK_PUAN, ARALIK_PAY * abs(ana)):
        alt = ust = ana
    return {"alt": alt, "ust": ust, "ana": ana, "bu_yil": bu, "onceki_yil": onceki, "kisa_ay": son["ay"] if kisa else None, **z}


def oranlar(kodlar: list[str], bugun: date | None = None, depo: dict | None = None, engelli: dict | None = None) -> dict[str, dict]:
    """{kod: hesapla çıktısı}. Rakamı KAP kontrolünden geçmeyen ya da yeni bilançosu okunmamış şirkette sayı yok, neden var."""
    depo = kd.depo_oku() if depo is None else depo
    engelli = kd.engelliler() if engelli is None else engelli
    rapor, liste, out = depo.get("rapor") or {}, depo.get("liste") or {}, {}
    for k in kodlar:
        o = hesapla(rapor.get(k), bugun)
        if "neden" not in o:
            if k in engelli:
                o = {"neden": KONTROL}
            elif liste.get(k) and rapor[k].get("imza") != kd._imza(liste[k]):
                o = {"neden": YENI_RAPOR}
        out[k] = o
    return out


def tahmin(tutar_tl: float, o: dict) -> tuple[float, float] | None:
    """(en düşük, en yüksek) tahmini brüt kâr, TL; oran çok oynamadıysa ikisi aynı. Oran yoksa None."""
    return None if "neden" in o else (tutar_tl * o["alt"], tutar_tl * o["ust"])
