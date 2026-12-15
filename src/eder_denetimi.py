"""Denetim (tek seferlik, Actions): bütün hisselerde adil değer tutarlılığı. Özet ~20 satır.

KTLEV hatasının (15.12.2026) başka hisselerde de olup olmadığı: çarpanlar bir fiyatla (oranlar sabah piyasa değeri
ya da tarama fiyatı), adil aralık ise bugünkü fiyatla hesaplanınca aralık iki fiyatın oranı kadar kayar.
Bakılanlar (ölçüt önceden: config/on_kayit.yaml, eder_tutarlilik):
  1. Fiyat farkı: bugünkü fiyat / tarama fiyatı, tarama fiyatı / çarpan fiyatı; %3'ten büyük fark sayısı.
  2. Aralık kayması: aynı hisse, ölçeksiz (eski kod) ile ölçekli (yeni kod) aralık ortası farkı.
  3. İç tutarlılık: alt <= orta <= üst, "Diğer modeller" adil fiyatı ile aralık ortası çok ayrışıyor mu (bilgi).
  4. Finans grupları: Aracı kurum grubundakiler (reel PD/DD alan) ve sektör etiketleri (KTLEV aracı kurum olmamalı).
Net borç verilmez (uygulama rapordan alır); FD/FAVÖK tarama verisindeki çarpanla çalışır.

python -m src.eder_denetimi  ->  raporlar/eder_denetimi_ozet.txt (ve ekrana)
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src import adil_aralik as aa
from src import adil_deger as ad
from src import finans_adil as fa
from src import fiyat_olcek

KOK = Path(__file__).resolve().parents[1]
CIKTI = KOK / "raporlar" / "eder_denetimi_ozet.txt"
FARK = 0.03
LIKIT_MN_USD = 0.5


def _fiyat(kod: str) -> float | None:
    from src import veri
    try:
        return float(veri.fiyat_gecmisi(kod, "5d")["Close"].dropna().iloc[-1])
    except Exception:
        return None


def _eski(kod, ev, fiyat, alt, v):
    """Ölçeksiz hesap (düzeltme öncesi davranış)."""
    asil = fiyat_olcek.olcekler
    fiyat_olcek.olcekler = lambda r, f: (1.0, 1.0)
    try:
        return aa.hesapla(kod, ev, fiyat, alt=alt, varsayim=v)
    finally:
        fiyat_olcek.olcekler = asil


def main() -> int:
    from src import evren as evm
    ev = evm.evren_verisi(tanilama=False)
    alt = aa.alt_sektor_haritasi()
    ev["sektor"] = ev.index.to_series().map(alt).fillna(ev["sektor"])
    v = fa.varsayimlari_getir()
    hacim = pd.to_numeric(ev.get("hacim_3a_mn_usd"), errors="coerce")
    kodlar = [k for k in ev.index if pd.notna(hacim.get(k)) and hacim.get(k) >= LIKIT_MN_USD]
    with ThreadPoolExecutor(max_workers=8) as h:
        fiyatlar = dict(zip(kodlar, h.map(_fiyat, kodlar)))

    canli_ekran, ekran_oran, kayma, ic, ayrisma, bos, hata = [], [], [], [], [], 0, []
    for kod in kodlar:
        fiyat = fiyatlar.get(kod)
        if not fiyat:
            continue
        r = ev.loc[kod]
        e, o = fiyat_olcek.ekran_fiyati(r), fiyat_olcek.oran_fiyati(r)
        if e:
            canli_ekran.append((kod, fiyat / e - 1))
        if e and o:
            ekran_oran.append((kod, e / o - 1))
        try:
            yeni = aa.hesapla(kod, ev, fiyat, alt=alt, varsayim=v)
            eski = _eski(kod, ev, fiyat, alt, v)
        except Exception as x:
            hata.append(f"{kod}: {type(x).__name__}")
            continue
        if yeni.get("orta") is None:
            bos += 1
            continue
        if eski.get("orta"):
            kayma.append((kod, yeni["orta"] / eski["orta"] - 1))
        if not (yeni["alt"] <= yeni["orta"] <= yeni["ust"]):
            ic.append(kod)
        try:
            aa.ozet_metni(yeni, fiyat)
            c = ad.canli_adil_deger(kod, ev, fiyat)
            if c.get("adil_fiyat") and abs(c["adil_fiyat"] / yeni["orta"] - 1) > 0.5:
                ayrisma.append(kod)
        except Exception as x:
            hata.append(f"{kod} özet/diğer: {type(x).__name__}")

    def say(lst):
        b = sorted([x for x in lst if abs(x[1]) > FARK], key=lambda x: -abs(x[1]))
        return len(b), ", ".join(f"{k} {d:+.0%}" for k, d in b[:8])

    n1, o1 = say(canli_ekran)
    n2, o2 = say(ekran_oran)
    n3, o3 = say(kayma)
    araci = [k for k in ev.index if ev["sektor"].get(k) == "Aracı kurum"]
    finans_disi = {k: ev["sektor"].get(k) for k in ("KTLEV", "ISMEN", "GEDIK", "INFO", "GLBMD") if k in ev.index}
    satir = [f"Adil değer denetimi {pd.Timestamp.now():%Y-%m-%d %H:%M} · {len(kodlar)} likit hisse "
             f"(≥{LIKIT_MN_USD} mn $/gün), fiyatı alınan {sum(1 for f in fiyatlar.values() if f)}",
             f"1a. Bugünkü fiyat ile tarama fiyatı %{FARK * 100:.0f}'ten çok farklı: {n1}/{len(canli_ekran)} ({o1})",
             f"1b. Tarama fiyatı ile çarpanların fiyatı farklı: {n2}/{len(ekran_oran)} ({o2})",
             f"2. Düzeltmeyle aralık ortası %{FARK * 100:.0f}'ten çok kayan: {n3}/{len(kayma)} ({o3})",
             f"3. alt<=orta<=üst bozuk: {len(ic)} {ic[:8]}; aralık boş: {bos}; "
             f"'Diğer modeller' ortadan %50+ ayrışan (bilgi): {len(ayrisma)} {ayrisma[:8]}",
             f"4. Aracı kurum grubu (reel PD/DD): {len(araci)} {araci[:15]}; etiketler: {finans_disi}",
             f"Hata: {len(hata)} {hata[:6]}",
             "Yalnız bilgi; puan, takip listesi, sepet değişmez. Yatırım tavsiyesi değildir."]
    metin = "\n".join(satir)
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(metin + "\n", encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
