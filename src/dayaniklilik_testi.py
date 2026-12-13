"""Düşüşte dayananlar (Y) ve birleşik puan (B) testi (ön kayıt: config/on_kayit.yaml, dayaniklilik_birlesik, 13.12.2026).

model_testi'nin verisiyle koşar: `SADECE=dayaniklilik python -m src.model_testi`.
Çıktı: raporlar/dayaniklilik_ozet_<tarih>.txt (kısa) ve raporlar/dayaniklilik_<tarih>.md.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

TEST_ADI = "dayaniklilik_birlesik"
DUSUS, TOPARLANMA = 0.15, 0.10
Y_HISSE, Y_TUT = 10, 52
O1_BIT, O2_BAS = pd.Timestamp("2018-12-31"), pd.Timestamp("2019-01-01")
ADAY, IZLEME, MIN_SINYAL = 0.95, 0.90, 8
Y_BAS = pd.Timestamp("2008-01-01")   # ön kayıt: zirve takibi 2008-01de başlar (düzeltme 13.12.2026)


def dusus_donemleri(endeks: pd.Series, dusus: float = DUSUS, toparlanma: float = TOPARLANMA) -> list[dict]:
    """Haftalık kapanıştan düşüş dönemleri; yalnız o gün bilinen bilgiyle. [{zirve, dip, sinyal, derinlik}]"""
    s = endeks.dropna()
    out, zirve_t, zirve, dip_t, dip, icinde = [], None, -np.inf, None, np.inf, False
    for t, v in s.items():
        if not icinde:
            if v > zirve:
                zirve_t, zirve = t, v
            if v <= (1 - dusus) * zirve:
                icinde, dip_t, dip = True, t, v
            continue
        if v < dip:
            dip_t, dip = t, v
        elif v >= (1 + toparlanma) * dip:
            out.append({"zirve": zirve_t, "dip": dip_t, "sinyal": t, "derinlik": float(dip / zirve - 1)})
            icinde, zirve_t, zirve, dip_t, dip = False, t, v, None, np.inf
    return out


def istikrar_puani(v: dict, q: tuple[int, int]) -> float:
    """1-5: model_testi Q kontrollerinden (3 kâr artışı + 3 net borç düşüşü) geçenlerin payı; < 4 kontrol ise 3."""
    from src import agirlik_testi as ag
    from src import model_testi as mt
    from src import tms29

    if not v:
        return 3.0
    kontrol, qq = [], q
    for _ in range(3):
        a = ag._tek_ceyrek_hedefte(v, "net", qq, q)
        b = ag._tek_ceyrek_hedefte(v, "net", tms29.onceki(*qq, 4), q)
        if a is not None and b is not None:
            kontrol.append(a > b)
        qq = tms29.onceki(*qq, 1)
    nb = [mt._net_borc(v, tms29.onceki(*q, i), q) for i in (3, 2, 1, 0)]
    for i in range(3):
        if nb[i] is not None and nb[i + 1] is not None:
            kontrol.append(nb[i + 1] < nb[i])
    if len(kontrol) < 4:
        return 3.0
    return 1.0 + 4.0 * sum(kontrol) / len(kontrol)


def sirali_sepet(sirali: list[str], likit30: list[str], kalip: tuple[int, int]) -> dict[str, float]:
    l30 = set(likit30)
    a = [x for x in sirali if x in l30][:kalip[0]]
    b = [x for x in sirali if x not in l30][:kalip[1]]
    return {x: 1.0 / sum(kalip) for x in a + b}


def sinif_y(yz: float | None, ustun: bool, n_sinyal: int) -> str:
    if yz is None or yz < IZLEME:
        return "ELENDİ"
    if yz >= ADAY and ustun and n_sinyal >= MIN_SINYAL:
        return "CANLIYA ADAY"
    return "İZLEMEDE"


def sinif_b(yz: float | None, a_ustun: bool, hedef: bool) -> str:
    if not a_ustun or yz is None or yz < IZLEME:
        return "ELENDİ"
    return "CANLIYA ADAY" if yz >= ADAY and hedef else "İZLEMEDE"


def calistir(c: dict) -> int:
    from src import adil_test as at
    from src import dogruluk as dg
    from src import model_testi as mt
    from src import temel_skor as ts
    from src import temel_test as tt

    if not dg.kayitli_mi(TEST_ADI):
        print(f"[hata] {TEST_ADI} için ön kayıt yok", flush=True)
        return 1
    idx, endeks, kapanis, toplam, tufe = c["idx"], c["endeks"], c["kapanis"], c["toplam"], c["tufe"]
    tutar_ort, spek, fo, calis, rng = c["tutar_ort"], c["spek_fiyat"], c["fo"], c["calis"], c["rng"]
    K, ev100, yeterli, mali, harita, kiyas = c["K"], c["ev100"], c["yeterli"], c["mali"], c["harita"], c["kiyas"]
    _y = mt._y
    pos = {t: i for i, t in enumerate(idx)}
    ozet, md = [], []

    def yuzde(s, rs, bas, bit):
        b = at.beceri(s, rs, bas, bit, esik=ADAY)
        return b["yuzdelik"] if b else None

    # ---------------------------------------------------------------- Y: düşüşte dayananlar
    don = dusus_donemleri(endeks[endeks.index >= Y_BAS])
    ev, y_sec, l_sec, ortusme, olay = {}, {}, {}, [], []
    for j, d in enumerate(don):
        s = d["sinyal"]
        e = [k for k in at.likit_evren(tutar_ort, kapanis, s, mt.LIKIT) if not bool(spek.at[s, k])]
        dr = (kapanis.loc[d["dip"], e] / kapanis.loc[d["zirve"], e] - 1).replace([np.inf, -np.inf], np.nan).dropna()
        ust = list(dr.sort_values(ascending=False, kind="mergesort").index[:Y_HISSE])
        o = pd.Series({k: mt._f(fo["oynaklik"], s, k) for k in e}, dtype=float).dropna().sort_values(kind="mergesort")
        dusuk = list(o.index[:Y_HISSE])
        alt30 = set(o.index[:math.ceil(len(o) * 0.30)])
        ortusme.append(len(set(ust) & alt30) / len(ust) if ust else np.nan)
        ev[s], y_sec[s], l_sec[s] = e, {k: 1 / Y_HISSE for k in ust}, {k: 1 / Y_HISSE for k in dusuk}
        cik = pos[s] + Y_TUT
        sonraki = pos[don[j + 1]["sinyal"]] if j + 1 < len(don) else len(idx)
        if cik < sonraki and cik < len(idx):
            y_sec[idx[cik]], l_sec[idx[cik]], ev[idx[cik]] = {}, {}, e

        def ort(ks):
            v = [x for x in (mt.ileri(toplam, pos[s], Y_TUT, k) for k in ks) if x is not None]
            return float(np.mean(v)) if v else None
        a_, b_ = ort(ust), ort(e)
        d["fark"] = a_ - b_ if a_ is not None and b_ is not None else None
        d["ortusme"] = ortusme[-1]
        olay.append(d)
    y_kaz = {"yz": None, "ustun": False}
    if don:
        s_y, s_l = calis(y_sec), calis(l_sec)
        rs = [calis(at.rastgele_secimler(ev, y_sec, rng)) for _ in range(at.RASTGELE_ADET)]
        donemler = [(d0, O1_BIT) for d0 in [min((x["sinyal"] for x in don if x["sinyal"] <= O1_BIT), default=None)] if d0]
        donemler.append((O2_BAS, mt.BIT))
        sat, yzs, ust_ok = [], [], []
        for bas, bit in donemler:
            n = sum(1 for x in don if bas <= x["sinyal"] <= bit)
            yy, yl, yzd = at.yillik(s_y, bas, bit), at.yillik(s_l, bas, bit), yuzde(s_y, rs, bas, bit) if n else None
            yzs.append(yzd)
            ust_ok.append(yy is not None and yl is not None and yy > yl)
            sat.append(f"{bas.year}-{bit.year}: {n} sinyal, yıllık {_y(yy)} vs düşük oynaklık {_y(yl)}, rastgele {_y(yzd, False)}")
        gec = [x["fark"] for x in olay if x["fark"] is not None]
        yz = None if (len(yzs) < 2 or None in yzs) else min(yzs)
        y_kaz = {"yz": yz, "ustun": all(ust_ok) and len(ust_ok) == 2}
        sinif = sinif_y(yz, y_kaz["ustun"], len(don))
        ozet.append(f"Y düşüşte dayananlar: {sinif} ({len(don)} düşüş dönemi, {don[0]['sinyal'].year}-2025). " + "; ".join(sat))
        ozet.append(f"Y bilgi: olayların {sum(f > 0 for f in gec)}/{len(gec)}'inde 12 ayda evren ortalamasını geçti "
                    f"(ortalama fark {_y(float(np.mean(gec)) if gec else None)}); en düşük oynaklıklı %30 ile örtüşme "
                    f"%{np.nanmean(ortusme) * 100:.0f}")
        md.append("## Y düşüş dönemleri\n\n" + at.tablo([{
            "Zirve": str(x["zirve"].date()), "Dip": str(x["dip"].date()), "Sinyal": str(x["sinyal"].date()),
            "Derinlik": _y(x["derinlik"]), "12 ay fark": _y(x["fark"]), "Örtüşme": _y(x["ortusme"], False)} for x in olay]))
    else:
        ozet.append("Y düşüşte dayananlar: hiç düşüş dönemi bulunamadı (veri hatası olabilir)")
    y_bilesen = y_kaz["yz"] is not None and y_kaz["yz"] >= IZLEME

    # ---------------------------------------------------------------- B: birleşik puan
    s_tar = [t for t in yeterli if t >= mt.SECIM_BAS]
    if len(s_tar) >= 8:
        a_sec, b_sec, listeler, farkli, n_bil = {}, {}, {}, [], 3 + int(y_bilesen)
        for t in s_tar:
            kd = K[t].loc[[k for k in ev100[t] if k in K[t].index]]
            S = pd.to_numeric(kd["skor"], errors="coerce")
            l30 = ev100[t][:mt.LIKIT30]
            a_sec[t] = mt.sepet(kd, S, mt.ESIK_CANLI, mt.SEPET_CANLI, l30)
            uygun = mt.uygun_liste(kd, S, mt.ESIK_CANLI)
            listeler[t] = list(uygun.index)
            L = mt.dusuk_oynaklik(t, ev100[t], fo["oynaklik"], kd)[1].reindex(uygun.index).fillna(3.0)
            q = tt.aciklanmis_son_ceyrek(t.date())
            Q = pd.Series({k: 3.0 if ts.finans_grubu_mu(harita.get(k)) else istikrar_puani(mali.get(k) or {}, q)
                           for k in uygun.index}, dtype=float)
            parca = [S.reindex(uygun.index), L, Q]
            if y_bilesen:
                once = [x for x in don if x["sinyal"] < t]
                if once:
                    d = once[-1]
                    dr = (kapanis.loc[d["dip"], ev100[t]] / kapanis.loc[d["zirve"], ev100[t]] - 1).replace(
                        [np.inf, -np.inf], np.nan).dropna()
                    parca.append((1 + 4 * dr.rank(pct=True)).reindex(uygun.index).fillna(3.0))
                else:
                    parca.append(pd.Series(3.0, index=uygun.index))
            df = pd.DataFrame({"b": sum(parca) / len(parca), "s": S.reindex(uygun.index)})
            sirali = list(df.sort_values(["b", "s"], ascending=False, kind="mergesort").index)
            b_sec[t] = sirali_sepet(sirali, l30, mt.SEPET_CANLI)
            farkli.append(set(b_sec[t]) != set(a_sec[t]))
        s_a, s_b = calis(a_sec), calis(b_sec)
        evr = {t: ev100[t] for t in s_tar}
        rs = [calis(at.rastgele_secimler(evr, b_sec, rng)) for _ in range(at.RASTGELE_ADET)]
        rl = [calis(at.rastgele_secimler(listeler, b_sec, rng)) for _ in range(at.RASTGELE_ADET)]
        sat, yzs, a_ok = [], [], []
        for bas, bit in ((s_tar[0], O1_BIT), (O2_BAS, mt.BIT)):
            yb, ya = at.yillik(s_b, bas, bit), at.yillik(s_a, bas, bit)
            yzd, yl = yuzde(s_b, rs, bas, bit), yuzde(s_b, rl, bas, bit)
            yzs.append(yzd)
            a_ok.append(yb is not None and ya is not None and yb > ya)
            dus = at.olc(s_b, tufe, bas, bit)["dusus"], at.olc(s_a, tufe, bas, bit)["dusus"]
            sat.append(f"{bas.year}-{bit.year}: yıllık {_y(yb)} vs canlı A {_y(ya)}, rastgele {_y(yzd, False)} "
                       f"(liste içi {_y(yl, False)}), en büyük düşüş {_y(dus[0])} / A {_y(dus[1])}")
        o2 = at.olc(s_b, tufe, O2_BAS, mt.BIT)
        hk = at.hedef_karari(o2, *kiyas(O2_BAS, mt.BIT), None)
        yz = None if None in yzs else min(yzs)
        sinif = sinif_b(yz, all(a_ok), hk[0])
        ozet.append(f"B birleşik puan ({n_bil} bileşen eşit: canlı skor, düşük oynaklık, istikrar"
                    f"{', dayanıklılık' if y_bilesen else ''}; {len(s_tar)} karar günü, sepet A'dan farklı "
                    f"%{np.mean(farkli) * 100:.0f}): {sinif}; hedef 1-3 Ö2 {'evet' if hk[0] else 'hayır'}. " + "; ".join(sat))
    else:
        ozet.append(f"B birleşik puan: yetersiz karar günü ({len(s_tar)})")
    ozet.append("Veri: model_testi ile aynı (borsapy fiyat, İş Yatırım mali tablo 2009'dan, katılım fonu nakit); "
                "endeks nominal BIST 100, düşüşler 2008-01den (ilk koşu yanlışlıkla 2002den aradı: Y Ö1 %26, B Ö1 A'nın gerisinde). Az örnek: düşüş dönemi sayısı yukarıda. Ö2'de L ve Q seçilirken 2021-25 görülmüştü.")
    ozet.append("Yatırım tavsiyesi değildir.")

    kok = mt.KOK / "raporlar"
    kok.mkdir(exist_ok=True)
    gun = date.today().isoformat()
    (kok / f"dayaniklilik_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    (kok / f"dayaniklilik_{gun}.md").write_text(
        f"# Düşüşte dayananlar ve birleşik puan ({gun})\n\nÖn kayıt: {TEST_ADI}.\n\n## Özet\n\n"
        + "\n".join(f"- {s}" for s in ozet) + "\n\n" + "\n\n".join(md) + "\n\nBilgi amaçlıdır, yatırım tavsiyesi değildir.\n",
        encoding="utf-8")
    print("\n".join(ozet), flush=True)
    return 0
