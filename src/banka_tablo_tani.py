"""Bankalarda İş Yatırım mali tablo formatı tanısı (tek seferlik, Mustafa 14.12.2026).

Soru: uygulama bankalarda solo mu konsolide mi kâr okuyor? Her finans grubu kodu için birkaç bankanın net kâr
satırlarını ve şirket kartı sayfasındaki format seçeneklerini kısa bir özete yazar
(raporlar/banka_tablo_tani_ozet.txt). Ağ isteği yalnız Actions'ta çalışır.
"""
from __future__ import annotations

import re
from pathlib import Path

import requests

BASE = "https://www.isyatirim.com.tr/_layouts/15/IsYatirim.Website/Common/Data.aspx/MaliTablo"
KART = "https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/sirket-karti.aspx?hisse={}"
GRUPLAR = ["XI_29", "XI_29K", "UFRS", "UFRS_K"]
# 2. koşu: sanayi, holding, sigorta, faktoring ve UFRS_K vermeyen banka
BANKALAR = ["THYAO", "KCHOL", "ARCLK", "ANHYT", "AKGRT", "GARFA", "VAKBN", "HALKB", "YKBNK"]
DONEM = [(2026, 9), (2025, 9), (2025, 12), (2024, 12)]
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.isyatirim.com.tr/"}
KAR = re.compile(r"(net d[öo]nem|d[öo]nem net|ana ortakl|kontrol g[üu]c[üu] olmayan|az[ıi]nl[ıi]k)", re.I)


def tablo(kod: str, grup: str) -> list[dict]:
    p = {"companyCode": kod, "exchange": "TRY", "financialGroup": grup}
    for i, (y, a) in enumerate(DONEM, 1):
        p[f"year{i}"], p[f"period{i}"] = y, a
    try:
        r = requests.get(BASE, params=p, headers=H, timeout=40)
        return r.json().get("value") or []
    except Exception:
        return []


def mlr(x) -> str:
    try:
        return f"{float(x) / 1e9:.2f}"
    except (TypeError, ValueError):
        return "-"


def main() -> None:
    satir = ["Banka mali tablo formatı tanısı (İş Yatırım MaliTablo). Dönemler: 9A26 | 9A25 | 2025 | 2024, milyar TL"]
    for kod in ("THYAO", "ANHYT", "GARFA", "VAKBN"):
        try:
            html = requests.get(KART.format(kod), headers=H, timeout=40).text
            etiket = re.findall(r'<option[^>]*value="((?:UFRS|XI_29|IFRS)[A-Z_]*)"[^>]*>([^<]{0,40})<', html)
            satir.append(f"{kod} kart sayfası format seçenekleri: {etiket[:6] or 'bulunamadı'}")
        except Exception as e:
            satir.append(f"{kod} kart sayfası okunamadı: {type(e).__name__}")
    for kod in BANKALAR:
        dolu = []
        for g in GRUPLAR:
            v = tablo(kod, g)
            if not v:
                continue
            dolu.append(g)
            for r in v:
                ad = str(r.get("itemDescTr", ""))
                if KAR.search(ad) and str(r.get("itemCode", "")).startswith("3"):
                    satir.append(f"{kod} {g} [{r.get('itemCode')}] {ad.strip()[:45]}: "
                                 f"{mlr(r.get('value1'))} | {mlr(r.get('value2'))} | {mlr(r.get('value3'))} | {mlr(r.get('value4'))}")
        satir.append(f"{kod}: veri dönen formatlar {dolu}")
    Path("raporlar").mkdir(exist_ok=True)
    Path("raporlar/banka_tablo_tani_ozet.txt").write_text("\n".join(satir) + "\n", encoding="utf-8")


def oran_tanisi() -> None:
    """3-4. koşu (4: kalem listesi değişen çeyrekler birleştirildi): uygulamanın kendi hattıyla (oranlar.hesapla) solo ve konsolide F/K, ROE, reel kâr büyümesi."""
    import borsapy as bp

    from src import oranlar, tms29
    from src import sirket_raporu as sr

    tms29.yukle()
    satir = ["Oran tanısı (oranlar.hesapla, 12 çeyrek): kod format: son çeyrek, çeyrek sayısı, F/K, ROE, reel kâr büyümesi"]
    for kod in ("ALBRK", "VAKBN", "ISCTR", "GARAN", "HALKB"):
        try:
            pdg = bp.Ticker(kod).info.get("marketCap")
        except Exception:
            pdg = None
        for g in ("UFRS", "UFRS_K"):
            try:
                df = sr.uzun_ceyrekler(kod, g, adet=12)
                tur = oranlar.tablo_turu(df, g)
                k = oranlar.kalemleri_ayikla(df, tur)
                r = oranlar.hesapla(k, tur, pdg, "banka")
                n = len(k.get("ana_net", {}))
                satir.append(f"{kod} {g}: {r.get('son_ceyrek')}, {n} çeyrek, F/K {r.get('fk')}, ROE {r.get('roe')}, "
                             f"büyüme {r.get('net_kar_buyume_reel')}; not {str(r.get('oran_notu') or '')[:80]}")
            except Exception as e:
                satir.append(f"{kod} {g}: hata {type(e).__name__}: {str(e)[:80]}")
    Path("raporlar").mkdir(exist_ok=True)
    Path("raporlar/banka_oran_tani_ozet.txt").write_text("\n".join(satir) + "\n", encoding="utf-8")



if __name__ == "__main__":
    import os
    oran_tanisi() if os.environ.get("TANI") == "oran" else main()
