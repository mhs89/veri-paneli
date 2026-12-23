"""İleri kayıt: kaynağın reddettiği fiyatları yeniden ister (kilitli tanım config/ileri_kayit_2027_fiyat.yaml, 23.12.2026).

Toplu indirme (toplam_getiri.uzun_veri_toplam) kaynak yoğunken reddedilen hisseyi uyarı yazıp atlıyor; burada atlananlar tek tek,
beklemeli olarak yeniden istenir. İşlem uzun_veri_toplam ile aynıdır, evren ve kurallar değişmez.
"""
from __future__ import annotations

import sys
import time

import pandas as pd


def iste(kod: str, baslangic: str) -> tuple[pd.DataFrame, pd.Series | None] | None:
    """(haftalık fiyat, temettü katkısı); 200 günden kısa geçmişli yeni hissede None; kaynak reddederse ya da boş dönerse hata."""
    import borsapy as bp

    from src import geri_test, veri
    from src import sinyal_testi as st
    from src import toplam_getiri as tg

    tk = bp.Ticker(kod)
    ham = veri._standartlastir(st.uzun_tarihce(tk, baslangic, kod))
    if not len(ham):
        raise RuntimeError("boş yanıt")
    if len(ham) <= 200:
        return None
    duz = veri.kurumsal_islem_duzelt(ham, kod)
    try:
        tem = veri._standartlastir(st.uzun_tarihce(tg._Temettulu(tk), baslangic, kod))
        katki = tg.tv_katkisi(ham["Close"], tem["Close"], duz["Close"]) if len(tem) > 200 else None
    except Exception as e:
        print(f"[bilgi] {kod} temettülü seri alınamadı: {type(e).__name__}", file=sys.stderr)
        katki = None
    return geri_test._haftalik(duz), katki


def tamamla(fiyatlar: dict[str, pd.DataFrame], katki, evren: list[str], baslangic: str, tekrar: int, bekle: float = 20.0) -> list[str]:
    """fiyatlar ve katki'yı yerinde tamamlar; yine inmeyen hisseleri döndürür."""
    eksik = [k for k in evren if k not in fiyatlar]
    for tur in range(tekrar):
        if not eksik:
            break
        if tur:
            time.sleep(bekle * tur)
        kalan = []
        for k in eksik:
            try:
                h = iste(k, baslangic)
            except Exception as e:
                print(f"[uyari] {k} yeniden istendi, inmedi: {type(e).__name__}", file=sys.stderr)
                kalan.append(k)
                continue
            if h is not None:
                fiyatlar[k] = h[0]
                if h[1] is not None and h[1].sum() > 0:
                    katki[k] = h[1].reindex(katki.index, fill_value=0.0)
        eksik = kalan
    return sorted(eksik)
