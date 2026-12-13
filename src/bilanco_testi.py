"""Bilanço puanı testi (ön kayıt bilanco_testi, 13.12.2026).

model_testi'nin verisi ve A kuralı aynen; B'de yalnız sanayi şirketlerinin bilanço grubu değişir:
net borç/FAVÖK 0,4 (0,5/1,5/3,0/4,0 düşük iyi) + FAVÖK/net finansman gideri 0,4 (1,5/3/5/8 yüksek iyi) + cari oran 0,2.
Çalışma: model_testi.main veri hazırlığını yapar, EK_DEGERLENDIRME kancasıyla buraya döner (diğer aileler koşmaz).
Özet: raporlar/bilanco_testi_ozet.txt (~10 satır). Sonuç canlıya alınmaz.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import model_testi as mt
from src import temel_skor as ts
from src import temel_test as tt

TEST_ADI = "bilanco_testi"
KOK = Path(__file__).resolve().parent.parent
OZET = KOK / "raporlar" / "bilanco_testi_ozet.txt"
BECERI, IZLEME = 0.95, 0.90
ILK_BIT = pd.Timestamp("2020-12-31")

_ORJ_GRUP = ts.grup_puanlari
_ORJ_METRIK = mt.metrik
_ORJ_KESIT = mt.kesit_skor


def bilanco_b(m: dict) -> float | None:
    olcu = [(ts._kademe(m.get("net_borc_favok"), [0.5, 1.5, 3.0, 4.0]), 0.4),
            (ts._kademe(m.get("favok_fin_karsilama"), [1.5, 3.0, 5.0, 8.0], dusuk_iyi=False), 0.4),
            (ts._kademe(m.get("cari_oran"), [0.8, 1.0, 1.3, 1.8], dusuk_iyi=False), 0.2)]
    var = [(p, a) for p, a in olcu if p is not None]
    return sum(p * a for p, a in var) / sum(a for _, a in var) if var else None


def grup_puanlari_b(m: dict, gp: dict | None = None) -> dict:
    g = _ORJ_GRUP(m, gp)
    finans = bool(m.get("banka")) or ts.finans_grubu_mu(m.get("sektor_grubu")) or ts.finans_grubu_mu(m.get("sektor"))
    if not finans:
        g["bilanco"] = bilanco_b(m)
    return g


def metrik_ek(kod, t, v, y, c, pdg, fo, verim, sektor) -> dict:
    m = _ORJ_METRIK(kod, t, v, y, c, pdg, fo, verim, sektor)
    m["favok_fin_karsilama"] = tt.gostergeler(v, y, c, pdg).get("favok_fin_karsilama")
    return m


def kesit_iki(t, evren, mali, pay, kapanis, fo, verim, harita, kurallar) -> pd.DataFrame:
    """A (canlı) kesiti + B skoru (skor_b, bicak_b, spek_b, tavan_b)."""
    a = _ORJ_KESIT(t, evren, mali, pay, kapanis, fo, verim, harita, kurallar)
    ts.grup_puanlari = grup_puanlari_b
    try:
        b = _ORJ_KESIT(t, evren, mali, pay, kapanis, fo, verim, harita, kurallar)
    finally:
        ts.grup_puanlari = _ORJ_GRUP
    a["skor_b"] = b["skor"].reindex(a.index)
    a["spek_b"] = b["spek"].reindex(a.index)
    a["kesik_b"] = b["kesik"].reindex(a.index)
    return a


def degerlendir(L: dict) -> int:
    K, ev100, yeterli, calis, rastgele = L["K"], L["ev100"], L["yeterli"], L["calis"], L["rastgele"]
    tufe, kiyas, bist_tr = L["tufe"], L["kiyas"], L["bist_tr"]
    tar = [t for t in yeterli if t >= mt.A_BAS]
    if len(tar) < 8:
        return _yaz([f"Bilanço puanı testi: yetersiz veri ({len(tar)} karar günü)."], 1)

    def secim(sutun, spek):
        out = {}
        for t in tar:
            e = [k for k in ev100[t] if k in K[t].index]
            k = K[t].loc[e].copy()
            k["spek"] = k[spek].fillna(False).astype(bool)
            out[t] = mt.sepet(k, K[t][sutun], mt.ESIK_CANLI, mt.SEPET_CANLI, ev100[t][:mt.LIKIT30])
        return out

    sa, sb = secim("skor", "spek"), secim("skor_b", "spek_b")
    ra, rb = calis(sa), calis(sb)
    evr = {t: ev100[t] for t in tar}
    y = {(ad, bas): at.yillik(s, bas, bit) for ad, s in (("A", ra), ("B", rb))
         for bas, bit in ((tar[0], ILK_BIT), (mt.SINAV_BAS, mt.BIT))}
    ob = at.olc(rb, tufe, mt.SINAV_BAS, mt.BIT)
    kb, kk, kf = kiyas(mt.SINAV_BAS, mt.BIT)
    hk = at.hedef_karari(ob, kb, kk, kf, None)
    rs = rastgele(sb, evr)
    sinav = {t: v for t, v in sb.items() if t >= mt.SINAV_BAS}
    bec_b = at.beceri(rb, rs, mt.SINAV_BAS, mt.BIT, esik=BECERI)
    bec_a = at.beceri(ra, rastgele(sa, evr), mt.SINAV_BAS, mt.BIT, esik=BECERI)
    yuz_b = bec_b["yuzdelik"] if bec_b else None
    ustun = all(y[("B", b)] is not None and y[("A", b)] is not None and y[("B", b)] > y[("A", b)]
                for b in (tar[0], mt.SINAV_BAS))
    if yuz_b is not None and yuz_b >= BECERI and ustun and hk[0]:
        karar = "CANLI ADAYI (onayınla)"
    elif yuz_b is not None and yuz_b >= IZLEME and ustun:
        karar = "İZLEMEYE (12 ay ileri kayıt)"
    else:
        karar = "BIRAKILIR"
    fark = np.mean([len(set(sb[t]) - set(sa[t])) / max(len(sb[t]), 1) for t in tar if sb[t]]) if tar else None
    kesik = int(sum(K[t]["kesik_b"].fillna(False).astype(bool).sum() - K[t]["kesik"].fillna(False).astype(bool).sum()
                    for t in sinav))

    def p(v):
        return "–" if v is None else f"%{v * 100:.1f}"
    satir = [
        f"Bilanço puanı testi ({pd.Timestamp.today():%d.%m.%Y}, ön kayıt bilanco_testi): {karar}.",
        f"Sınav 2021-2025 yıllık: B {p(y[('B', mt.SINAV_BAS)])}, A (canlı) {p(y[('A', mt.SINAV_BAS)])}, BIST 100 TG {p(kb['yillik'])}.",
        f"{tar[0]:%Y}-2020 yıllık: B {p(y[('B', tar[0])])}, A {p(y[('A', tar[0])])}.",
        f"Rastgele yüzdelik (sınav): B {p(yuz_b)}, A {p(bec_a['yuzdelik'] if bec_a else None)}; çıta %95, izleme %90.",
        f"Hedef maddeleri 1-3: {'evet' if hk[0] else 'hayır'}; B iki dönemde de A'dan iyi: {'evet' if ustun else 'hayır'}.",
        f"B'nin A'dan farklı seçtiği hisse payı ortalama {p(fark)}; tavana takılan ek hisse-gün (sınav): {kesik}.",
        f"Karar günü: {len(tar)} ({tar[0].date()} - 2025). Mali arşiv sürüm {tt.ARSIV_SURUM}.",
        "Yatırım tavsiyesi değildir.",
    ]
    return _yaz(satir, 0)


def _yaz(satir: list[str], kod: int) -> int:
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(satir) + "\n", encoding="utf-8")
    print("\n".join(satir))
    return kod


def main() -> int:
    from src import dogruluk as dg
    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] bilanco_testi için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    mt.metrik = metrik_ek
    mt.kesit_skor = kesit_iki
    mt.EK_DEGERLENDIRME = degerlendir
    return mt.main()


if __name__ == "__main__":
    raise SystemExit(main())
