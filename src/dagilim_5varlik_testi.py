"""Dağılım: 5 varlık (hisse, altın, gümüş, katılım fonu, döviz). Ön kayıt config/on_kayit.yaml, dagilim_5varlik (13.12.2026).

Taban T canlı kural (birlesik_test.DAGILIM, Ocak/Temmuz). D: reel faiz < 0 iken fonun yarısı dövizde (aylık kontrol).
K: ons 40 haftalık ortalamanın 1,20 katı üstünde ve 13 haftada +%15 ise altının yarısı dövizde (1,10 altına inince geri).
G: altının 1/4'ü gümüşte. D ve K'nın durum serileri 500 kez dairesel kaydırılarak rastgele kıyas yapılır.

    python -m src.dagilim_5varlik_testi -> raporlar/dagilim_5varlik_<tarih>.md, raporlar/dagilim_5varlik_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "dagilim_5varlik"
SECIM = (pd.Timestamp("2010-07-01"), pd.Timestamp("2020-12-31"))
SINAV = (pd.Timestamp("2021-01-01"), pd.Timestamp("2025-12-31"))
ON_YIL = (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-12-31"))
MALIYET = 0.004
RASTGELE = 500
MIN_KAYMA = 26
ONS_GRAM = 31.1035
K_AC, K_KAPA, K_HIZ, K_HAFTA, K_ORT = 1.20, 1.10, 0.15, 13, 40
VARLIK = ("hisse", "altin", "gumus", "fon", "doviz")


# ----------------------------------------------------------------- sinyaller
def d_durumu(reel: pd.Series, idx: pd.DatetimeIndex) -> pd.Series:
    """Her ayın ilk haftasında reel < 0 mı; ay boyunca tutulur; işlem bir hafta sonra (shift 1)."""
    r = reel.reindex(idx)
    durum, son = {}, False
    ay_once = None
    for t in idx:
        if (t.year, t.month) != ay_once:
            ay_once = (t.year, t.month)
            v = r.get(t)
            son = bool(v < 0) if v is not None and not pd.isna(v) else False
        durum[t] = son
    return pd.Series(durum).shift(1, fill_value=False).astype(bool)


def k_durumu(ons: pd.Series) -> pd.Series:
    """Ons kırpma durumu (gecikmeli histerezis); işlem bir hafta sonra."""
    ort = ons.rolling(K_ORT, min_periods=K_ORT).mean()
    hiz = ons / ons.shift(K_HAFTA) - 1
    durum, acik = {}, False
    for t in ons.index:
        o, m, h = ons.get(t), ort.get(t), hiz.get(t)
        if not acik and pd.notna(o) and pd.notna(m) and pd.notna(h) and o >= K_AC * m and h >= K_HIZ:
            acik = True
        elif acik and pd.notna(o) and pd.notna(m) and o < K_KAPA * m:
            acik = False
        durum[t] = acik
    return pd.Series(durum).shift(1, fill_value=False).astype(bool)


# ----------------------------------------------------------------- simülasyon
def hedef(h: dict, d: bool, k: bool, g: bool, d_altin: bool = False) -> dict:
    gum = h["altin"] * 0.25 if g else 0.0
    alt = h["altin"] - gum
    dov_a = alt * 0.5 if k else 0.0
    dov_f = h["fon"] * 0.5 if d else 0.0
    return {"hisse": h["hisse"], "altin": alt - dov_a, "gumus": gum, "fon": h["fon"] - dov_f,
            "doviz_a": dov_a, "doviz_f": 0.0 if d_altin else dov_f, "altin_f": dov_f if d_altin else 0.0}


def simule(vg: pd.DataFrame, hedefler: dict, bas, bit, d_s: pd.Series | None = None,
           k_s: pd.Series | None = None, g: bool = False, d_altin: bool = False) -> pd.Series:
    """Haftalık değer serisi (bas'tan sonraki ilk dengelemede 1). vg kolonları: VARLIK."""
    idx = vg.index[(vg.index >= bas - pd.Timedelta(days=7)) & (vg.index <= bit)]
    tar = [t for t in sorted(hedefler) if t in idx]
    if not tar:
        return pd.Series(dtype=float)
    R = vg.reindex(idx).fillna(0.0)
    w, V, d_eski, k_eski = None, 1.0, False, False
    deger = {}
    for t in idx[idx >= tar[0]]:
        if w is not None:
            r = R.loc[t]
            buyu = {a: x * (1 + r[a.split("_")[0]]) for a, x in w.items()}
            top = sum(buyu.values())
            V *= top
            w = {a: x / top for a, x in buyu.items()} if top else w
        d = bool(d_s.get(t, False)) if d_s is not None else False
        k = bool(k_s.get(t, False)) if k_s is not None else False
        yeni = None
        if t in hedefler:
            yeni = hedef(hedefler[t], d, k, g, d_altin)
        elif w is not None and (d != d_eski or k != k_eski):
            yeni = dict(w)
            df = "altin_f" if d_altin else "doviz_f"
            yeni.setdefault(df, 0.0)
            if d and not d_eski:
                yeni[df] += yeni["fon"] * 0.5
                yeni["fon"] *= 0.5
            elif d_eski and not d:
                yeni["fon"] += yeni[df]
                yeni[df] = 0.0
            if k and not k_eski:
                yeni["doviz_a"] += yeni["altin"] * 0.5
                yeni["altin"] *= 0.5
            elif k_eski and not k:
                yeni["altin"] += yeni["doviz_a"]
                yeni["doviz_a"] = 0.0
        if yeni is not None:
            if w is not None:
                V *= 1 - MALIYET * 0.5 * sum(abs(yeni[a] - w.get(a, 0.0)) for a in yeni)
            w = yeni
        d_eski, k_eski = d, k
        deger[t] = V
    return pd.Series(deger)


def kaydir(s: pd.Series, k: int) -> pd.Series:
    return pd.Series(np.roll(s.to_numpy(), k), index=s.index)


def rastgele_yuzdelik(vg, hedefler, durum: pd.Series, ad: str, deger, rng, d_altin: bool = False) -> float | None:
    from src import adil_test as at

    n = len(durum)
    if deger is None or n < 3 * MIN_KAYMA:
        return None
    ys = []
    for k in rng.integers(MIN_KAYMA, n - MIN_KAYMA, RASTGELE):
        kd = kaydir(durum, int(k))
        s = simule(vg, hedefler, *SINAV, d_s=kd if ad in ("D", "DA") else None, k_s=kd if ad == "K" else None,
                   d_altin=d_altin)
        y = at.yillik(s, *SINAV)
        if y is not None:
            ys.append(y)
    return float((np.array(ys) < deger).mean()) if ys else None


def sinif(gecti: bool, yzd: float | None) -> str:
    if not gecti or yzd is None or yzd < 0.90:
        return "ELENİR"
    return "CANLIYA ADAY" if yzd >= 0.95 else "İZLEMEDE (12 ay)"


# ----------------------------------------------------------------- veri
def _evds_kur() -> pd.DataFrame | None:
    yol = KOK / "data" / "evds_makro.csv"
    if not yol.exists():
        return None
    df = pd.read_csv(yol, parse_dates=["Tarih"]).set_index("Tarih").sort_index()
    return df[["usdtry", "eurtry"]].apply(pd.to_numeric, errors="coerce")


def kur_serileri(idx: pd.DatetimeIndex) -> tuple[pd.Series | None, pd.Series | None, str]:
    import borsapy as bp

    from src import adil_test as at

    out, kaynak = {}, []
    ev = _evds_kur()
    for kod, sut in (("USD", "usdtry"), ("EUR", "eurtry")):
        s = None
        try:
            s = at._gunluk_haftalik(bp.FX(kod).history(start="2008-01-01")["Close"]).reindex(idx, method="ffill")
            if s.dropna().empty or s.dropna().index[0] > SECIM[0]:
                s = None
        except Exception as e:
            print(f"[uyari] {kod} borsapy: {e}", file=sys.stderr)
        if s is None and ev is not None:
            s = ev[sut].dropna().reindex(idx, method="ffill")
            kaynak.append(f"{kod} EVDS aylık")
        elif s is not None:
            kaynak.append(f"{kod} borsapy haftalık")
        out[kod] = s
    return out.get("USD"), out.get("EUR"), ", ".join(kaynak)


def main() -> int:
    import borsapy as bp

    altin_kosu = "--altin" in sys.argv[1:]
    test_adi = "dagilim_altin" if altin_kosu else TEST_ADI

    from src import adil_test as at
    from src import dogruluk as dg
    from src import katilim_fonu, vergi
    from src import toplam_getiri as tg
    from src.birlesik_test import DAGILIM, reel_faiz, rejim
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(test_adi):
        print(f"[hata] {test_adi} için ön kayıt yok", file=sys.stderr)
        return 1
    kural = kurallari_oku()["geri_test"]
    evren = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
    fiyatlar, endeks, enflasyon, katki, _ = tg.uzun_veri_toplam(evren, "2008-01-01")
    endeks = endeks[endeks.index <= SINAV[1]]
    idx = endeks.index
    fiyatlar = {k: v[v.index <= SINAV[1]] for k, v in fiyatlar.items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    katki = katki.reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = enflasyon.reindex(idx, method="ffill")

    faiz, faiz_kaynak = None, "borsapy TCMB"
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    if faiz is None or faiz.empty:
        yol = KOK / "data" / "faiz_evds.csv"
        if yol.exists():
            fe = pd.read_csv(yol, parse_dates=["Tarih"]).set_index("Tarih").sort_index()
            faiz, faiz_kaynak = pd.to_numeric(fe["politika"], errors="coerce").dropna(), "EVDS politika"
    fon_kod, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", "2010-01-01")
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = at._gunluk_haftalik(bp.FX("gram-altin").history(start="2008-01-01")["Close"]).reindex(idx, method="ffill")
    try:
        gumus = at._gunluk_haftalik(bp.FX("gram-gumus").history(start="2008-01-01")["Close"]).reindex(idx, method="ffill")
    except Exception as e:
        print(f"[uyari] gümüş: {e}", file=sys.stderr)
        gumus = pd.Series(np.nan, index=idx)
    usd, eur, kur_kaynak = kur_serileri(idx)

    hatalar = []
    for ad, s in (("gram altın", altin), ("USD", usd), ("EUR", eur)):
        if s is None or s.dropna().empty or s.dropna().index[0] > SECIM[0] + pd.Timedelta(days=14):
            hatalar.append(ad)
    if fon_r.loc[SECIM[0]:].isna().any():
        hatalar.append("fon")
    gun = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    if hatalar:
        ozet = [f"Dağılım testi ({test_adi}): VERİ HATASI, sonuç yok (eksik: {', '.join(hatalar)}).", "Yatırım tavsiyesi değildir."]
        (KOK / "raporlar" / f"{test_adi}_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
        print("\n".join(ozet))
        return 1

    t_ay = bp.Inflation().tufe(start="2008-01-01")
    t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
    reel = reel_faiz(faiz, pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100, idx)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, at.LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    altin_r = altin.pct_change(fill_method=None)
    gumus_r = gumus.pct_change(fill_method=None)
    gumus_kapsam = gumus.dropna().index[0] if gumus.notna().any() else None
    doviz = 0.5 * usd / usd.dropna().iloc[0] + 0.5 * eur / eur.dropna().iloc[0]
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "altin": altin_r,
                       "gumus": gumus_r.where(gumus_r.notna(), altin_r), "fon": fon_r,
                       "doviz": doviz.pct_change(fill_method=None)}, index=idx)
    ons = altin / usd * ONS_GRAM
    d_s, k_s = d_durumu(reel, idx), k_durumu(ons)

    tarihler = at.dengeleme_tarihleri(idx, SECIM[0], SINAV[1])
    hedefler = {t: DAGILIM[rejim(reel.get(t))] for t in tarihler}
    if altin_kosu:
        return altin_main(vg, hedefler, d_s, tufe, gun, fon_kod, kur_kaynak, faiz_kaynak)
    var = {"T": {}, "D": {"d_s": d_s}, "K": {"k_s": k_s}, "G": {"g": True}, "DK": {"d_s": d_s, "k_s": k_s}}
    olcu = {}
    for donem, (a, b) in (("secim", SECIM), ("sinav", SINAV), ("on_yil", ON_YIL)):
        for ad, kw in var.items():
            s = simule(vg, hedefler, a, b, **kw)
            olcu[(donem, ad)] = at.olc(s, tufe, a, b) if len(s) else {}
    rng = np.random.default_rng(2026)
    yzd = {"D": rastgele_yuzdelik(vg, hedefler, d_s, "D", olcu[("sinav", "D")].get("yillik"), rng),
           "K": rastgele_yuzdelik(vg, hedefler, k_s, "K", olcu[("sinav", "K")].get("yillik"), rng)}

    def ust(ad, donem):
        a, b = olcu[(donem, ad)].get("yillik"), olcu[(donem, "T")].get("yillik")
        return a is not None and b is not None and a > b

    def hedef_ok(ad):
        a, b = olcu[("sinav", ad)].get("acik_fark"), olcu[("sinav", "T")].get("acik_fark")
        return a is not None and b is not None and a >= b - 1e-12

    karar = {}
    for ad in ("D", "K"):
        g = ust(ad, "secim") and ust(ad, "sinav") and hedef_ok(ad)
        karar[ad] = sinif(g, yzd[ad])
    dd_g, dd_t = olcu[("sinav", "G")].get("dusus"), olcu[("sinav", "T")].get("dusus")
    g_ok = ust("G", "secim") and ust("G", "sinav") and hedef_ok("G") and dd_g is not None and dd_t is not None \
        and dd_g >= dd_t - 0.02
    karar["G"] = "İZLEMEDE (12 ay)" if g_ok else "ELENİR"

    y = at._y

    def sat(ad):
        o = olcu
        return (f"seçim {y(o[('secim', ad)].get('yillik'))}, sınav {y(o[('sinav', ad)].get('yillik'))}, "
                f"10 yıl {y(o[('on_yil', ad)].get('yillik'))}; sınav 12 ay reel %10+ {y(o[('sinav', ad)].get('acik_fark'), False)}, "
                f"en büyük düşüş {y(o[('sinav', ad)].get('dusus'))}")
    d_oran = float(d_s.loc[SECIM[0]:SINAV[1]].mean())
    k_oran = float(k_s.loc[SECIM[0]:SINAV[1]].mean())
    k_ac = int((k_s.loc[SECIM[0]:SINAV[1]].astype(int).diff() == 1).sum())
    ozet = [f"Dağılım 5 varlık (ön kayıt dagilim_5varlik): D {karar['D']}, K {karar['K']}, G {karar['G']}",
            f"T canlı kural: {sat('T')}",
            f"D döviz (reel<0): {sat('D')}; rastgele yüzdelik {y(yzd['D'], False)}; haftaların %{d_oran*100:.0f}'inde açık",
            f"K altın kırpma: {sat('K')}; rastgele yüzdelik {y(yzd['K'], False)}; {k_ac} kez açıldı, haftaların %{k_oran*100:.0f}'inde açık",
            f"G gümüş: {sat('G')}",
            f"DK (bilgi): {sat('DK')}",
            f"Veri: hisse BIST 100 toplam getiri tahmini, altın gram altın, gümüş gram gümüş "
            f"({'veri ' + f'{gumus_kapsam:%Y-%m}' + ' sonrası' if gumus_kapsam is not None else 'YOK, altın getirisi'}), "
            f"fon {fon_kod or 'politika faizi %85'}, döviz %50 USD + %50 EUR faizsiz ({kur_kaynak}), faiz {faiz_kaynak}; 2008-2025 haftalık.",
            "Hiçbiri canlıya onaysız geçmez.",
            "Yatırım tavsiyesi değildir."]
    tablo = ["| Dönem | Varyant | Yıllık | Reel | 12 ay reel %10+ | En büyük düşüş |", "|---|---|---|---|---|---|"]
    for (d, ad), o in olcu.items():
        tablo.append(f"| {d} | {ad} | {y(o.get('yillik'))} | {y(o.get('reel'))} | {y(o.get('acik_fark'), False)} | {y(o.get('dusus'))} |")
    metin = "# Dağılım: 5 varlık\n\n" + "\n".join(f"- {o}" for o in ozet) + "\n\n" + "\n".join(tablo) + "\n"
    (KOK / "raporlar" / f"dagilim_5varlik_{gun}.md").write_text(metin, encoding="utf-8")
    (KOK / "raporlar" / f"dagilim_5varlik_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


def altin_main(vg, hedefler, d_s, tufe, gun, fon_kod, kur_kaynak, faiz_kaynak) -> int:
    """Ön kayıt dagilim_altin: D'nin fon yarısını gram altına taşıyan tek varyant (DA), T ve D ile yan yana."""
    from src import adil_test as at

    var = {"T": {}, "D": {"d_s": d_s}, "DA": {"d_s": d_s, "d_altin": True}}
    olcu = {}
    for donem, (a, b) in (("secim", SECIM), ("sinav", SINAV), ("on_yil", ON_YIL)):
        for ad, kw in var.items():
            s = simule(vg, hedefler, a, b, **kw)
            olcu[(donem, ad)] = at.olc(s, tufe, a, b) if len(s) else {}
    yzd = {}
    for ad, kw in (("D", {}), ("DA", {"d_altin": True})):
        rng = np.random.default_rng(2026)
        yzd[ad] = rastgele_yuzdelik(vg, hedefler, d_s, ad, olcu[("sinav", ad)].get("yillik"), rng, **kw)
    o = olcu

    def g(donem, ad, k):
        return o[(donem, ad)].get(k)

    def ust(ad, ref, donem):
        a, b = g(donem, ad, "yillik"), g(donem, ref, "yillik")
        return a is not None and b is not None and a > b

    hedef_ok = (g("sinav", "DA", "acik_fark") is not None and g("sinav", "T", "acik_fark") is not None
                and g("sinav", "DA", "acik_fark") >= g("sinav", "T", "acik_fark") - 1e-12)
    karar = sinif(ust("DA", "T", "secim") and ust("DA", "T", "sinav") and hedef_ok, yzd["DA"])
    dd_a, dd_d = g("sinav", "DA", "dusus"), g("sinav", "D", "dusus")
    yerine = (karar != "ELENİR" and ust("DA", "D", "sinav") and yzd["DA"] is not None and yzd["D"] is not None
              and yzd["DA"] >= yzd["D"] and dd_a is not None and dd_d is not None and dd_a >= dd_d - 0.02)
    y = at._y

    def sat(ad):
        return (f"seçim {y(g('secim', ad, 'yillik'))}, sınav {y(g('sinav', ad, 'yillik'))}, 10 yıl {y(g('on_yil', ad, 'yillik'))}; "
                f"sınav 12 ay reel %10+ {y(g('sinav', ad, 'acik_fark'), False)}, en büyük düşüş {y(g('sinav', ad, 'dusus'))}")
    ozet = [f"Dağılım altın varyantı (ön kayıt dagilim_altin): DA {karar}; D'nin yerine geçer mi: {'EVET' if yerine else 'HAYIR'}",
            f"T canlı kural: {sat('T')}",
            f"D dolar/euro (reel<0): {sat('D')}; rastgele yüzdelik {y(yzd['D'], False)}",
            f"DA gram altın (reel<0): {sat('DA')}; rastgele yüzdelik {y(yzd['DA'], False)}",
            f"D açık haftalar: %{float(d_s.loc[SECIM[0]:SINAV[1]].mean())*100:.0f}; DA açıkken altın payı ~%40",
            f"Veri: hisse BIST 100 toplam getiri tahmini, altın gram altın, fon {fon_kod or 'politika faizi %85'}, "
            f"döviz %50 USD + %50 EUR faizsiz ({kur_kaynak}), faiz {faiz_kaynak}; 2008-2025 haftalık.",
            "Başka varyant denenmez; canlıya onaysız geçmez.",
            "Yatırım tavsiyesi değildir."]
    (KOK / "raporlar" / f"dagilim_altin_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
