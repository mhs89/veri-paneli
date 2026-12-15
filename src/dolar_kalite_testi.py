"""Ön kayıt dolar_ucuzluk_kalite (15.12.2026): dolarda ucuz VE kârlı VE canlı skor >= 3.

dolar_ucuzluk_hisse ile aynı veri, evren, karar günü, ucuzluk ölçüsü ve portföy; karar günü bilinen
veriyle canlı skor (model_testi.kesit_skor) >= 3 ve F/K > 0 filtresi. 10'dan az hisse geçerse boş yer
nakitte. Özet: raporlar/dolar_kalite_ozet_<tarih>.txt (~10 satır). Canlıya onaysız geçmez.
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from src import dolar_ucuzluk_testi as du

TEST_ADI = "dolar_ucuzluk_kalite"
SKOR_ESIK = 3.0
N_HISSE = 10
AGIRLIK = 1.0 / N_HISSE
KAPSAM_ESIK = 0.70
KAPSAM_GUN = 0.80
MIN_ORT_HISSE = 5


def sinif(kosul: bool, yzd: float | None) -> str:
    if not kosul or yzd is None or yzd < 0.95:
        return "ELENDİ"
    return "CANLIYA ADAY" if yzd >= 0.99 else "İZLEMEDE"


def uygun(skor_df: pd.DataFrame, evren: list[str]) -> list[str]:
    """Filtreyi geçenler: skor >= 3 ve F/K > 0 (evren sırasıyla)."""
    d = skor_df.reindex(evren)
    skor = pd.to_numeric(d["skor"], errors="coerce")
    fk = pd.to_numeric(d["fk"], errors="coerce")
    return [k for k in evren if skor.get(k, np.nan) >= SKOR_ESIK and fk.get(k, np.nan) > 0]


def secim(oran: pd.Series, havuz: list[str]) -> list[str]:
    o = oran.reindex(havuz).dropna()
    return list(o.nsmallest(N_HISSE).index)


def agirlikli(s: dict) -> dict:
    """Her hisse %10; kalan nakit (adil_test.portfoy dict ağırlık)."""
    return {t: {k: AGIRLIK for k in ks} for t, ks in s.items()}


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import model_testi as mt
    from src import sinyal_testi as st
    from src import temel_skor as ts
    from src import tms29
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src import vergi

    if not dg.kayitli_mi(TEST_ADI):
        print(f"[hata] {TEST_ADI} için ön kayıt yok", file=sys.stderr)
        return 1
    gun = date.today().isoformat()
    (du.KOK / "raporlar").mkdir(exist_ok=True)
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kurallar = ts.kurallari_oku()
    kural = kurallar["geri_test"]

    def _yok():
        raise RuntimeError("kopya yok (model_testi koşusu gerekir)")

    paket, _ = vk.al("model_fiyat", _yok)
    faiz, fon_kod, fon, _altin = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    usd_g = vk.al("kur_usd", lambda: at._gunluk_haftalik(bp.FX("USD").history(start=du.VERI_BAS)["Close"]))[0]
    mali, pay, harita = vk.al("model_mali", _yok)[0]
    harita = harita or {}

    st.CIKISLAR.update(paket["cikislar"])
    fiyatlar = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    endeks_tam = paket["endeks"]
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    katki_tam = paket["katki"].reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    fo = mt.fiyat_olculeri(kapanis_tam, endeks_tam)

    idx = idx_tam[idx_tam <= du.ANA[1]]
    endeks = endeks_tam.loc[idx]
    kapanis = kapanis_tam.loc[idx]
    tutar_ort = tutar_tam.rolling(26, min_periods=13).mean().loc[idx]
    katki = katki_tam.loc[idx]
    tufe = paket["enflasyon"].reindex(idx, method="ffill")
    usd = usd_g.reindex(idx, method="ffill") if usd_g is not None else None
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    ozet: list[str] = []
    if usd is None or usd.loc[du.BILGI[0]:].isna().any() or fon_r.loc[du.BILGI[0]:].isna().any():
        ozet.append("VERİ HATASI: USD ya da fon serisi eksik, sonuç yok.")
        return _yaz(ozet, gun, vk)

    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    R = at.tutma_getirisi(tg.toplam_getiri(getiri, katki), dict(st.CIKISLAR), fon_r)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist = tg.endeks_toplam(endeks, katki, w_end.shift(1))

    oran = du.ucuzluk(kapanis, usd)
    tarihler = at.dengeleme_tarihleri(idx, du.BILGI[0], du.ANA[1], aylar=(1, 4, 7, 10))
    sec, evrenler, havuzlar, kapsam = {}, {}, {}, {}
    for t in tarihler:
        ev100 = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        ev250 = at.likit_evren(tutar_ort, kapanis, t, mt.GENIS)
        df = mt.kesit_skor(t, ev250, mali, pay, kapanis_tam, fo, verim_tam, harita, kurallar)
        e = [k for k in ev100 if k in df.index]
        kapsam[t] = float(1.0 - df.loc[e, "veri_yok"].mean()) if e else 0.0
        ev = list(oran.loc[t, ev100].dropna().index)   # dolar_ucuzluk_hisse ile aynı evren
        evrenler[t] = ev
        havuzlar[t] = uygun(df, ev)
        sec[t] = secim(oran.loc[t], havuzlar[t])

    ana_bas = du.ANA[0] - pd.Timedelta(days=7)
    t_ana = [t for t in tarihler if t >= ana_bas]
    kapsamli = float(np.mean([kapsam[t] >= KAPSAM_ESIK for t in t_ana]))
    ort_n = float(np.mean([len(sec[t]) for t in t_ana]))
    deger = at.portfoy(R, agirlikli(sec), fon_r)
    olc = {d: at.olc(deger, tufe, a, b) for d, (a, b) in (("ana", du.ANA), ("bilgi", du.BILGI))}
    sec_ana = {t: sec[t] for t in t_ana}
    deger_ana = at.portfoy(R, agirlikli(sec_ana), fon_r)
    y = at.yillik(deger_ana, *du.ANA)
    bist_o = at.olc(bist, tufe, *du.ANA)
    tufe_y = at.yillik(tufe, *du.ANA)
    usd_y = at.yillik(deger_ana / usd, *du.ANA)
    olc_ana = at.olc(deger_ana, tufe, *du.ANA)

    # dolar_ucuzluk_hisse karşılığı (bilgi)
    eski = {t: list(oran.loc[t, evrenler[t]].dropna().nsmallest(N_HISSE).index) for t in t_ana}
    y_eski = at.yillik(at.portfoy(R, eski, fon_r), *du.ANA)

    rng = np.random.default_rng(2026)
    r1, r2, r3 = [], [], []
    for _ in range(du.RASTGELE):
        a = {t: list(rng.choice(evrenler[t], size=min(len(s), len(evrenler[t])), replace=False)) if s else []
             for t, s in sec_ana.items()}
        r1.append(at.yillik(at.portfoy(R, agirlikli(a), fon_r), *du.ANA))
        b = du.sektor_esli(sec_ana, {t: evrenler[t] for t in t_ana}, harita, rng)
        r2.append(at.yillik(at.portfoy(R, agirlikli(b), fon_r), *du.ANA))
        c = {t: list(rng.choice(havuzlar[t], size=len(s), replace=False)) if s else [] for t, s in sec_ana.items()}
        r3.append(at.yillik(at.portfoy(R, agirlikli(c), fon_r), *du.ANA))

    def yzd(r):
        r = [x for x in r if x is not None]
        return float(np.mean([x < y for x in r])) if r and y is not None else None

    p1, p2, p3 = yzd(r1), yzd(r2), yzd(r3)
    if kapsamli < KAPSAM_GUN or ort_n < MIN_ORT_HISSE:
        karar = f"VERİ YETERSİZ (kapsamlı gün %{kapsamli*100:.0f}, ortalama hisse {ort_n:.1f}); sınıf verilmez"
    else:
        kosul = y is not None and bist_o.get("yillik") is not None and tufe_y is not None \
            and y > bist_o["yillik"] and y > tufe_y
        karar = sinif(kosul, min(p1, p2) if p1 is not None and p2 is not None else None)
    son = max(sec)
    ozet += [
        f"Dolarda ucuz + kârlı + skor >= 3 (ön kayıt {TEST_ADI}): {karar}; 2016-2025 yıllık {du._y(y)} "
        f"(BIST 100 TG {du._y(bist_o.get('yillik'))}, TÜFE {du._y(tufe_y)}), rastgele yüzdelik {du._y(p1, False)}, "
        f"sektör eşli {du._y(p2, False)} (eşik %99).",
        f"Bilgi: kalite havuzundan rastgele yüzdelik {du._y(p3, False)} (ortanca {du._y(_ort(r3))}); rastgele ortanca "
        f"{du._y(_ort(r1))}, sektör eşli ortanca {du._y(_ort(r2))}.",
        f"Bilgi: en büyük düşüş {du._y(olc_ana.get('dusus'))} (BIST 100 {du._y(bist_o.get('dusus'))}); dolar bazlı yıllık "
        f"{du._y(usd_y)}; filtresiz dolar_ucuzluk_hisse aynı koşuda {du._y(y_eski)}.",
        f"Bilgi: ortalama tutulan hisse {ort_n:.1f}/10 (ortalama nakit %{(1-ort_n/N_HISSE)*100:.0f}), ortalama havuz "
        f"{np.mean([len(havuzlar[t]) for t in t_ana]):.0f} hisse; skor kapsamı >= %70 olan karar günü %{kapsamli*100:.0f}.",
        f"Bilgi 2013-07 – 2015 (hayatta kalma yanlılığı): yıllık {du._y(olc['bilgi'].get('yillik'))}.",
        f"{len(t_ana)} karar günü (çeyreklik). Son seçim ({son:%Y-%m}): {', '.join(sec[son]) or 'yok (nakit)'}.",
        f"Veri: sabit kopya (fiyat, mali arşiv, sektör haritası), USD borsapy, fon {fon_kod or 'politika faizi %85'}; "
        f"maliyet %0,4, temettü dahil.",
    ]
    return _yaz(ozet, gun, vk)


def _ort(r):
    r = [x for x in r if x is not None]
    return float(np.median(r)) if r else None


def _yaz(ozet: list[str], gun: str, vk) -> int:
    ozet = ozet + [vk.satir(), "Canlıya onaysız geçmez. Yatırım tavsiyesi değildir."]
    (du.KOK / "raporlar" / f"dolar_kalite_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
