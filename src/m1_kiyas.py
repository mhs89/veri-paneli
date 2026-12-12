"""M1 ağırlık karışımı ile bugünkü birleşik puanın (C) yan yana testi (ön kayıt: config/on_kayit.yaml, m1_kiyas).

Veri, takvim ve portföy kodu src/agirlik_testi.py ile aynıdır. Çıktı: raporlar/m1_kiyas_ozet_<tarih>.txt (kısa özet).
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import agirlik_testi as ag

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "m1_kiyas"
M1 = ag.KARISIMLAR["M1. Temettü + kâr yönü + momentum (2016-2021 ağırlıkları)"]
PENCERE_ESIK = 0.60


def pencere_payi(a: pd.Series, b: pd.Series) -> float | None:
    """İki 12 aylık pencere serisinde (aynı başlangıç ayları) a'nın b'den yüksek olduğu pencerelerin payı."""
    ortak = a.dropna().index.intersection(b.dropna().index)
    return float((a[ortak] > b[ortak]).mean()) if len(ortak) else None


def karar(m1: dict, c: dict, pay: float | None) -> tuple[bool, list[str]]:
    """Ön kayıtlı üç madde. dusus negatif ya da pozitif yazılmış olabilir; mutlak değer karşılaştırılır."""
    def var(*x):
        return all(v is not None and v == v for v in x)
    m = [("yıllık getiri C'den yüksek", var(m1["yillik"], c["yillik"]) and m1["yillik"] > c["yillik"]),
         ("en büyük düşüş C'ninkinden derin değil", var(m1["dusus"], c["dusus"]) and abs(m1["dusus"]) <= abs(c["dusus"])),
         (f"12 aylık pencerelerin en az %{PENCERE_ESIK*100:.0f}'ında önde", pay is not None and pay >= PENCERE_ESIK)]
    return all(v for _, v in m), [f"{'evet' if v else 'hayır'}: {ad}" for ad, v in m]


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import katilim_fonu, tms29, vergi
    from src import sinyal_testi as st
    from src import temel_test as tt
    from src import toplam_getiri as tg
    from src.teknik_filtreler import spekulatif
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] m1_kiyas için ön kayıt yok", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    BAS, BIT = ag.BAS, ag.BIT
    kural = kurallari_oku()["geri_test"]
    evren_tum = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
    fiyatlar, endeks_tam, enflasyon, katki_tam, _ = tg.uzun_veri_toplam(evren_tum, "2016-01-01")
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    tutar_ort_tam = tutar_tam.rolling(26, min_periods=13).mean()
    katki_tam = katki_tam.reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    mom_tam = ag.momentum_6_1(kapanis_tam)
    spek_tam = spekulatif(kapanis_tam).fillna(False)

    idx = idx_tam[idx_tam <= BIT]
    endeks = endeks_tam.loc[idx]
    kapanis = kapanis_tam.loc[idx]
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    toplam = tg.toplam_getiri(getiri, katki_tam.loc[idx])
    tufe = enflasyon.reindex(idx, method="ffill")
    tutar_ort = tutar_ort_tam.loc[idx]
    faiz = None
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    _, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2016-01-01")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    R = at.tutma_getirisi(toplam, dict(st.CIKISLAR), fon_r)

    tarihler = ag.karar_tarihleri(idx, BAS, BIT)
    evrenler = {t: at.likit_evren(tutar_ort, kapanis, t, ag.LIKIT) for t in tarihler}
    gerekli = sorted({k for ev in evrenler.values() for k in ev})
    son = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler, (y, c) = [], ag.MALI_BAS
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    mali = {}
    for k in gerekli:
        try:
            mali[k] = tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
    kar = ag.kar_yonu_serisi(mali, tarihler).reindex(columns=kapanis_tam.columns)
    olc_df = {"temettu": verim_tam, "momentum": mom_tam, "kar_yonu": kar}

    esas = pd.DataFrame(index=idx)
    try:
        esas = st.uygulama_verisi(fiyatlar, idx, ag.LIKIT, enflasyon=enflasyon)["esas"]
    except Exception as e:
        print(f"[uyari] esas faaliyet verisi: {type(e).__name__}: {e}", file=sys.stderr)
    esas = esas.reindex(index=idx, columns=kapanis.columns)
    mom26 = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)

    secim = {"M1": ag.secimler(M1, tarihler, evrenler, olc_df, spek_tam),
             "C": {t: at.sec_birlesik(mom26.loc[t], verim_tam.loc[t], esas.loc[t], evrenler[t], spek_tam.loc[t],
                                      set(evrenler[t][:30])) for t in tarihler}}
    seri = {k: at.portfoy(R, v, fon_r) for k, v in secim.items()}
    o = {k: at.olc(s, tufe, BAS, BIT) for k, s in seri.items()}
    pay = pencere_payi(at.kayan_12(seri["M1"], tufe, BAS, BIT), at.kayan_12(seri["C"], tufe, BAS, BIT))
    gecti, maddeler = karar(o["M1"], o["C"], pay)

    rng = np.random.default_rng(at.TOHUM)
    ev_r = {t: ag.uygun_evren(evrenler[t], spek_tam.loc[t]) for t in tarihler}
    yuzde = {}
    for k in seri:
        rastgele = [at.portfoy(R, at.rastgele_secimler(ev_r, secim[k], rng), fon_r) for _ in range(at.RASTGELE_ADET)]
        b = at.beceri(seri[k], rastgele, BAS, BIT)
        yuzde[k] = b["yuzdelik"] if b else None
    alt = {k: [at.yillik(s, a, b) for _, a, b in ag.ALT_DONEMLER] for k, s in seri.items()}

    y = lambda v: "–" if v is None else f"%{v*100:.1f}"
    satirlar = [f"M1 vs C (bugünkü birleşik puan), {BAS:%Y}-{BIT:%Y}, ön kayıt m1_kiyas, {date.today():%d.%m.%Y}",
                f"Yıllık (maliyet sonrası): M1 {y(o['M1']['yillik'])}, C {y(o['C']['yillik'])}",
                f"En büyük düşüş: M1 {y(o['M1']['dusus'])}, C {y(o['C']['dusus'])}",
                f"12 aylık pencerede M1 önde: {y(pay)} ({o['M1']['pencere']} pencere)",
                *maddeler,
                f"KARAR: {'M1 AÇIKÇA DAHA İYİ' if gecti else 'M1 açıkça daha iyi DEĞİL (canlı skor değişmez)'}",
                f"Bilgi, rastgele yüzdelik: M1 {y(yuzde['M1'])}, C {y(yuzde['C'])}",
                f"Bilgi, alt dönem yıllık 2019-21 / 2022-25: M1 {y(alt['M1'][0])} / {y(alt['M1'][1])}, "
                f"C {y(alt['C'][0])} / {y(alt['C'][1])}"]
    yol = KOK / "raporlar" / f"m1_kiyas_ozet_{date.today().isoformat()}.txt"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    print("\n".join(satirlar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
