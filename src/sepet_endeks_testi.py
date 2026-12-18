"""Sepet - BIST 30 endeks fonu karşılaştırması (ön kayıt: config/on_kayit.yaml, sepet_endeks, 18.12.2026).

Soru: canlı sepet kuralı (adil_kiyas A zinciri, düzeltilmiş motor), maliyetten sonra BIST 30'u (temettülü,
endeks fonu ücreti düşülmüş) anlamlı biçimde geçiyor mu? Sonra sepet/endeks karışımları. Yalnız rapor;
canlı kural ve kod değişmez. Çıktı: raporlar/sepet_endeks_ozet_<tarih>.txt (kısa). Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import agirlik_testi as ag
from src import model_testi as mt
from src import temel_skor as ts
from src import temel_test as tt
from src.adil_kiyas_testi import bosluklu_getiri

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "sepet_endeks"
MALIYETLER = {"%0,4 (ana)": 0.004, "%0,6 (kayma +0,2)": 0.006, "%0,9 (kayma +0,5)": 0.009}
UCRETLER = {"%2,0 (ana)": 0.020, "%1,0": 0.010, "%2,5": 0.025, "%0 (bilgi)": 0.0}
KARISIM_PAYLARI = (0.0, 0.25, 0.50, 0.75, 1.0)
AYRILIS = -0.30
BLOK, TEKRAR = 26, 5000


def olcek_duzelt(s: pd.Series) -> tuple[pd.Series, int]:
    """Endeks bölme (ör. 2020'de 100'e bölme): tek haftada %95'ten büyük düşüş/20 kattan büyük artış ölçeklenir."""
    s = s.copy()
    say = 0
    r = s / s.shift(1)
    for t in r.index[(r < 0.05) | (r > 20)]:
        oran = float(r.loc[t])
        s.loc[s.index < t] = s.loc[s.index < t] * oran
        say += 1
    return s, say


def ucret_dus(s: pd.Series, ucret: float) -> pd.Series:
    """Yıllık fon ücretini haftalık düş (değer serisi)."""
    g = s.pct_change(fill_method=None).fillna(0.0)
    h = (1 - ucret) ** (1 / 52) - 1
    return ((1 + g) * (1 + h)).cumprod() * float(s.dropna().iloc[0])


def oynaklik(s: pd.Series, bas, bit) -> float | None:
    d = s[(s.index >= bas) & (s.index <= bit)].dropna().pct_change(fill_method=None).dropna()
    return float(d.std() * np.sqrt(52)) if len(d) > 20 else None


def fazla_bootstrap(a: pd.Series, b: pd.Series, bas, bit, blok: int = BLOK, tekrar: int = TEKRAR,
                    tohum: int = at.TOHUM) -> dict | None:
    """Haftalık log getiri farkı; kayan blok bootstrap. Yıllık fazla getiri, %90 aralık, P(fazla > 0)."""
    df = pd.DataFrame({"a": a, "b": b})
    df = df[(df.index >= bas) & (df.index <= bit)].dropna()
    d = (np.log(df["a"]).diff() - np.log(df["b"]).diff()).dropna().to_numpy()
    n = len(d)
    if n < 2 * blok:
        return None
    rng = np.random.default_rng(tohum)
    k = int(np.ceil(n / blok))
    ort = np.empty(tekrar)
    for i in range(tekrar):
        bs = rng.integers(0, n - blok + 1, size=k)
        ort[i] = np.concatenate([d[j:j + blok] for j in bs])[:n].mean()
    yil = np.exp(ort * 52) - 1
    lo, hi = np.quantile(yil, [0.05, 0.95])
    return {"fazla": float(np.exp(d.mean() * 52) - 1), "alt": float(lo), "ust": float(hi),
            "p_poz": float((yil > 0).mean()), "hafta": n}


def karar_metni(b: dict | None) -> str:
    if not b:
        return "ölçülemedi"
    if b["alt"] > 0:
        return "sepet anlamlı biçimde geçiyor"
    return "fark var, anlamlı değil" if b["fazla"] > 0 else "geçmiyor"


def _y(v, isaret=True):
    return mt._y(v, isaret)


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import geri_test, veri
    from src import sinyal_testi as st
    from src import tms29, vergi
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src.evren import sektor_haritasi

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] sepet_endeks için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kurallar = ts.kurallari_oku()
    kural = kurallar["geri_test"]

    # ---- veri: adil_kiyas / model_testi ile aynı sabit kopya
    def _fiyat_indir():
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, mt.VERI_BAS)
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    st.CIKISLAR.update(paket["cikislar"])
    cikislar = dict(st.CIKISLAR)
    fiyatlar = {k: v for k, v in paket["fiyatlar"].items() if len(v)}
    endeks_tam, enflasyon, katki_tam = paket["endeks"], paket["enflasyon"], paket["katki"]
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    tutar_ort_tam = tutar_tam.rolling(26, min_periods=13).mean()
    katki_tam = katki_tam.reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    fo = mt.fiyat_olculeri(kapanis_tam, endeks_tam)

    idx = idx_tam[idx_tam <= mt.BIT]
    endeks, kapanis, katki = endeks_tam.loc[idx], kapanis_tam.loc[idx], katki_tam.loc[idx]
    tufe = enflasyon.reindex(idx, method="ffill")
    tutar_ort = tutar_ort_tam.loc[idx]
    faiz, _fon_kod, fon, _altin = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    R = at.tutma_getirisi(tg.toplam_getiri(bosluklu_getiri(kapanis), katki), cikislar, fon_r, ayrilis=AYRILIS)

    # ---- XU030 (ayrı kopya parçası)
    def _xu030():
        return st.tam_seri(lambda: geri_test._haftalik(veri._standartlastir(
            st.uzun_tarihce(bp.Index("XU030"), mt.VERI_BAS, "XU030")))["Close"], mt.VERI_BAS, "XU030")

    xu030_ham = vk.al("sepet_xu030", _xu030)[0]
    xu030_ham.index = pd.to_datetime(xu030_ham.index)
    if xu030_ham.index.tz is not None:
        xu030_ham.index = xu030_ham.index.tz_localize(None)
    xu030_ham, bolme = olcek_duzelt(xu030_ham.dropna())
    xu030 = xu030_ham.reindex(idx, method="ffill", limit=1)

    tarihler = ag.karar_tarihleri(idx, mt.SECIM_BAS, mt.BIT)
    ev100 = {t: at.likit_evren(tutar_ort, kapanis, t, mt.LIKIT) for t in tarihler}
    ev250 = {t: at.likit_evren(tutar_ort, kapanis, t, mt.GENIS) for t in tarihler}

    def _mali_indir():   # model_testi._mali_indir ile aynı (kopya yoksa)
        from concurrent.futures import ThreadPoolExecutor
        gerekli = sorted({k for ev in ev250.values() for k in ev})
        son = tt.aciklanmis_son_ceyrek(date.today())
        ceyrekler, (y, c) = [], mt.MALI_BAS
        while (y, c) <= son:
            ceyrekler.append((y, c))
            y, c = (y, c + 1) if c < 4 else (y + 1, 1)

        def mali_al(k):
            try:
                return k, tt.mali_veri(k, ceyrekler)
            except Exception:
                return k, {}

        def pd_al(k):
            try:
                return k, bp.Ticker(k).info.get("marketCap")
            except Exception:
                return k, None
        with ThreadPoolExecutor(max_workers=6) as h:
            m = dict(h.map(mali_al, gerekli))
            p = {k: v for k, v in h.map(pd_al, gerekli) if v}
        try:
            hr = sektor_haritasi()
        except Exception:
            hr = {}
        return m, p, hr

    mali, pay, harita = vk.al("model_mali", _mali_indir)[0]

    # ---- sepet: adil_kiyas A zinciri aynen
    K, kapsam = {}, {}
    for t in tarihler:
        if t < mt.A_BAS - pd.Timedelta(days=7):
            continue
        df = mt.kesit_skor(t, ev250[t], mali, pay, kapanis_tam, fo, verim_tam, harita, kurallar)
        df["sektor"] = [harita.get(k) for k in df.index]
        K[t] = df
        e = [k for k in ev100[t] if k in df.index]
        kapsam[t] = float(1.0 - df.loc[e, "veri_yok"].mean()) if e else 0.0
    a_tar = [t for t in K if kapsam[t] >= mt.KAPSAM_ESIK and t >= mt.A_BAS]
    if len(a_tar) < 8:
        print(f"[hata] yetersiz karar günü ({len(a_tar)})", file=sys.stderr)
        return 1
    a_secim = {t: mt.sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], mt.ESIK_CANLI,
                           mt.SEPET_CANLI, ev100[t][:mt.LIKIT30]) for t in a_tar}
    bas, bit = a_tar[0], mt.BIT
    hisse_payi = float(np.mean([sum(s.values()) for s in a_secim.values()]))

    # ---- BIST 30 toplam getiri vekili (XU030 fiyat × en likit 30 net temettü)
    w30 = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, mt.LIKIT30)
        if ev:
            v = tutar_ort.loc[t, ev]
            w30.loc[t, ev] = (v / v.sum()).values
    b30_tr = tg.endeks_toplam(xu030, katki, w30.shift(1))
    kapsam30 = float(xu030[(idx >= bas) & (idx <= bit)].notna().mean())
    xr = pd.DataFrame({"a": xu030.pct_change(fill_method=None), "b": endeks.pct_change(fill_method=None)})
    xr = xr[(xr.index >= bas) & (xr.index <= bit)].dropna()
    korel = float(xr["a"].corr(xr["b"])) if len(xr) > 20 else None

    def olc(s):
        o = at.olc(s, tufe, bas, bit)
        return o["yillik"], o["reel"], o["dusus"], oynaklik(s, bas, bit)

    def satir(ad, s):
        y, r, d, v = olc(s)
        return f"{ad}: yıllık {_y(y)}, reel {_y(r)}, en büyük düşüş {_y(d)}, oynaklık {_y(v, False)}"

    ozet = [f"Veri: {vk.satir()} {len(fiyatlar)} hisse, çıkan {len(cikislar)}; dönem {bas.date()} - {bit.date()}, "
            f"{len(a_tar)} karar; XU030 kapsama {_y(kapsam30, False)}, XU100 ile korelasyon "
            f"{'-' if korel is None else f'{korel:.2f}'}, ölçek düzeltmesi {bolme}. Sepette ort. hisse payı "
            f"{_y(hisse_payi, False)} (kalanı katılım fonunda)."]

    sepetler = {ad: at.portfoy(R, a_secim, fon_r, maliyet=m) for ad, m in MALIYETLER.items()}
    endeksler = {ad: ucret_dus(b30_tr, u) for ad, u in UCRETLER.items()}
    s_ana, e_ana = sepetler["%0,4 (ana)"], endeksler["%2,0 (ana)"]
    ozet.append(satir("Sepet (maliyet %0,4)", s_ana))
    ozet.append(satir("BIST 30 fon (ücret %2,0)", e_ana))
    b = fazla_bootstrap(s_ana, e_ana, bas, bit)
    if b:
        ozet.append(f"ANA: sepetin BIST 30'a göre yıllık fazlası {_y(b['fazla'])}, %90 aralık {_y(b['alt'])} / "
                    f"{_y(b['ust'])}, fazla>0 olasılığı {_y(b['p_poz'], False)} -> {karar_metni(b)}.")
    duy = []
    for sa, s in sepetler.items():
        for ea, e in endeksler.items():
            if sa.endswith("(ana)") and ea.endswith("(ana)"):
                continue
            if not (sa.endswith("(ana)") or ea.endswith("(ana)")):
                continue
            bb = fazla_bootstrap(s, e, bas, bit)
            if bb:
                duy.append(f"sepet {sa.split()[0]}/ücret {ea.split()[0]}: {_y(bb['fazla'])} "
                           f"[{_y(bb['alt'])}, {_y(bb['ust'])}]")
    ozet.append("Duyarlılık (yıllık fazla, %90 aralık): " + "; ".join(duy) + ".")

    gv = pd.DataFrame({"sepet": s_ana.pct_change(fill_method=None), "endeks": e_ana.pct_change(fill_method=None)})
    gv = gv[gv.index >= bas]
    deng = [gv.index[0]] + at.dengeleme_tarihleri(gv.index, bas + pd.Timedelta(days=14), bit, aylar=(1,))
    kr = []
    for p in KARISIM_PAYLARI:
        k = at.varlik_dagilimi(gv, {t: {"sepet": p, "endeks": 1 - p} for t in deng})
        y, r, d, v = olc(k)
        kr.append(f"{int(p * 100)}/{int(round((1 - p) * 100))}: {_y(y)}, reel {_y(r)}, düşüş {_y(d)}, oyn. {_y(v, False)}")
    ozet.append("Karışımlar (sepet/endeks, ana senaryo, Ocak dengeleme): " + " | ".join(kr) + ".")
    ozet.append("%87 tanımı: aynı tarihlerde, aynı ağırlıkla, aynı 6 en likit 30 + 4 diğer kalıbıyla, skoru hesaplanmış "
                "likit 100'den çekilen 500 rastgele sepetin yüzde kaçının 2015-2025 yıllık bileşik getirisi canlı "
                "kuralınkinden düşük (yani %87 = rastgele sepetlerin %87'sini geçti; %13 daha az getiri demek değil).")
    ozet.append("Sınırlar: tarihsel sepet zinciri canlıdan farklı (çeyreklik karar, sektör sınırı yok); tarihsel BIST 30 "
                "üyeliği yok (temettü için o günün en likit 30'u vekil); geçmiş piyasa değeri bugünkünden taşınıyor; "
                "fon ücreti dışında takip farkı yok sayıldı. Yatırım tavsiyesi değildir.")
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"sepet_endeks_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n",
                                                                                       encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    sys.exit(main())
