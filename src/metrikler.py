"""borsapy'den skor kartı metriklerini toplar.

Her alan ayrı ayrı denenir; alınamayan metrik None kalır ve skorun veri kapsamını düşürür.
NOT: Bu modül canlı veriyle henüz test edilmedi (geliştirme ortamı veri sitelerine erişemiyor).
İlk çalıştırmada alan adları ve birimler kontrol edilmeli.
"""
from __future__ import annotations

import math
import sys

import pandas as pd

from src import teknik, veri

BANKALAR = {"AKBNK", "GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN", "TSKB", "SKBNK", "ALBRK", "QNBTR", "ICBCT"}


def _guvenli(fn, varsayilan=None, etiket: str | None = None):
    try:
        deger = fn()
    except Exception as e:
        if etiket:
            print(f"[uyari] {etiket}: {type(e).__name__}: {e}", file=sys.stderr)
        return varsayilan
    if deger is None or (isinstance(deger, float) and math.isnan(deger)):
        return varsayilan
    return deger


def _oran(deger):
    """Yüzde olarak gelen değeri orana çevirir (6.2 -> 0.062)."""
    if deger is None:
        return None
    return deger / 100 if deger > 1 else deger


def topla(kod: str, endeks_gunluk: pd.DataFrame | None = None) -> dict:
    import borsapy as bp

    t = bp.Ticker(kod)
    # info tembel yüklenen bir nesne; dict() ile toplu çevirmek eksik tek bir alanda
    # KeyError verip tüm alanları kaybettiriyordu. Her alan ayrı ayrı okunur.
    info_nesnesi = _guvenli(lambda: t.info, etiket=f"{kod} info")
    alanlar = ["trailingPE", "priceToBook", "enterpriseToEbitda", "dividendYield", "sector", "marketCap", "netDebt", "foreignRatio"]
    info = {a: _guvenli(lambda a=a: info_nesnesi.get(a), etiket=f"{kod} info.{a}") for a in alanlar} if info_nesnesi is not None else {}
    hedef = _guvenli(lambda: t.analyst_price_targets, {}, etiket=f"{kod} analist hedefi") or {}
    if not hedef.get("mean"):
        print(f"[uyari] {kod} analist hedefi bulunamadı", file=sys.stderr)

    m: dict = {
        "banka": kod in BANKALAR,
        "fk": info.get("trailingPE"),
        "pddd": info.get("priceToBook"),
        "fd_favok": info.get("enterpriseToEbitda"),
        "temettu_verimi": info["dividendYield"] / 100 if info.get("dividendYield") is not None else None,  # kaynak her zaman yüzde verir
        "sektor": info.get("sector"),
        "yabanci_payi": _oran(info.get("foreignRatio")),
        "sektor_fk_medyan": None,  # tarama sırasında aynı sektördeki hisselerden doldurulur
    }

    # Net borç / FAVÖK: FD/FAVÖK ve piyasa değerinden türetilir (FD = PD + net borç)
    pd_deger, net_borc = info.get("marketCap"), info.get("netDebt")
    if m["fd_favok"] and pd_deger and net_borc is not None:
        favok = (pd_deger + net_borc) / m["fd_favok"]
        m["net_borc_favok"] = net_borc / favok if favok else None

    if hedef.get("mean") and hedef.get("high") is not None and hedef.get("low") is not None:
        m["hedef_dagilimi"] = (hedef["high"] - hedef["low"]) / hedef["mean"]
        m["hedef_ort"] = hedef["mean"]
        m["hedef_dusuk"], m["hedef_yuksek"] = hedef["low"], hedef["high"]

    gunluk = _guvenli(lambda: veri.fiyat_gecmisi(kod, "2y"), etiket=f"{kod} fiyat geçmişi")
    if gunluk is not None and len(gunluk) > 60:
        getiri = gunluk["Close"].pct_change().dropna()
        m["yillik_oynaklik"] = float(getiri.tail(252).std() * math.sqrt(252))
        m["ortalama_hacim_tl"] = float((gunluk["Close"] * gunluk["Volume"]).tail(20).mean())
        tek = _guvenli(lambda: teknik.ozet(gunluk, endeks_gunluk), {}, etiket=f"{kod} teknik") or {}
        m["goreceli_guc_26h"] = tek.get("goreceli_guc_26h")
        m["ema40h_ustunde"] = tek.get("ema40h_ustunde")
        m["zirve_kirilimi"] = tek.get("zirve_kirilimi")
        m["golden_cross"] = tek.get("golden_cross")
        m["kapanis"] = tek.get("kapanis")
        m["rsi_haftalik"] = tek.get("rsi_haftalik")

    # Kurum önerileri: hedeffiyat.com.tr AL/TUT/SAT sayıları, İş Yatırım önerisi ikinci kaynak
    ozet = _guvenli(lambda: t.recommendations_summary, {}, etiket=f"{kod} kurum önerileri") or {}
    if sum(ozet.values() if ozet else [0]):
        m["kurum_al"] = ozet.get("strongBuy", 0) + ozet.get("buy", 0)
        m["kurum_tut"] = ozet.get("hold", 0)
        m["kurum_sat"] = ozet.get("sell", 0) + ozet.get("strongSell", 0)
    isy = _guvenli(lambda: t.recommendations, {}, etiket=f"{kod} İş Yatırım önerisi") or {}
    m["isyatirim_oneri"] = isy.get("recommendation")
    if not m.get("hedef_ort") and isy.get("target_price"):
        m["hedef_ort"] = isy["target_price"]  # hedeffiyat çalışmazsa tek kurum hedefi
        m["hedef_kaynak"] = "İş Yatırım"

    # Hedef potansiyeli güncel kapanışa göre hesaplanır (kaynağın 'current' alanı boş gelebiliyor)
    fiyat = m.get("kapanis") or hedef.get("current")
    if m.get("hedef_ort") and fiyat:
        m["hedef_potansiyel"] = m["hedef_ort"] / fiyat - 1

    # Sektör (BIST sektör endeksi üyeliğinden) ve sektör görünüm puanı (endeks trendi, BIST 100'e göre gidiş)
    from src import sektor_durumu
    sek = _guvenli(lambda: sektor_durumu.sektor_puani(kod), (None, None, []), etiket=f"{kod} sektör görünümü")
    if sek and sek[0]:
        m["sektor_grubu"] = sek[0]
        m["sektor"] = m.get("sektor") or sek[0]
        m["makro_sektor_puani"] = sek[1]
        m["sektor_gorunum_gerekce"] = [u["metin"] for u in sek[2]]

    # Henüz otomatik doldurulmayanlar (Aşama 2b): yabancı payı değişimi, fon akışı,
    # faaliyet kârı son 4 çeyrek, Altman Z, banka oranları, hedef revizyon yönü.
    return m
