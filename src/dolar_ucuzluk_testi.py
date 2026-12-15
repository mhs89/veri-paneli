"""Ön kayıt dolar_ucuzluk_endeks ve dolar_ucuzluk_hisse (Mustafa 15.12.2026, dolar bazlı test).

A) BIST 100 dolar bazında kendi geçmişinin çok altındayken (60 ay ortalamasının %25+ altı) sonraki 12/24/36 ayın
   dolar getirisi. Ucuz ay göstergesi dairesel kaydırılarak rastgele kıyas (500).
B) Her hissenin dolar fiyatı kendi 260 haftalık ortalamasına göre: en ucuz 10 hisse (likit 100, çeyreklik) rastgele ve
   sektör eşli rastgele portföylerle kıyas, 2016-2025 (borsadan çıkanlar dahil).
Ölçütler config/on_kayit.yaml'da, sonuçtan önce yazıldı. Yalnız rapor; canlıya bir şey geçmez.

    python -m src.dolar_ucuzluk_testi   -> raporlar/dolar_ucuzluk_ozet_<tarih>.txt
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
RASTGELE = 500
# A
ORT_AY, ESIK_A, MIN_KAYMA_AY, ILERI = 60, 0.25, 24, (12, 24, 36)
# B
VERI_BAS = "2008-01-01"
PENCERE, MIN_HAFTA, N_HISSE = 260, 156, 10
ANA = (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-12-31"))
BILGI = (pd.Timestamp("2013-07-01"), pd.Timestamp("2015-12-31"))


def _y(v, isaret=True):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.1f}" if isaret else f"%{v*100:.0f}"


def sinif(fark_ok: bool, yzd: float | None) -> str:
    if not fark_ok or yzd is None or yzd < 0.90:
        return "ELENDİ"
    return "CANLIYA ADAY" if yzd >= 0.95 else "İZLEMEDE"


# ---------- A: endeks ----------
def endeks_tablosu(usd: pd.Series) -> pd.DataFrame:
    usd = usd.dropna()
    df = pd.DataFrame({"usd": usd})
    df["ort60"] = usd.shift(1).rolling(ORT_AY, min_periods=ORT_AY).mean()
    df["ort120"] = usd.shift(1).rolling(120, min_periods=120).mean()
    df["zirve"] = usd.cummax()
    df["ucuz"] = (usd <= (1 - ESIK_A) * df["ort60"]).where(df["ort60"].notna())
    df["ucuz_zirve"] = usd <= 0.5 * df["zirve"]
    df["ucuz120"] = (usd <= (1 - ESIK_A) * df["ort120"]).where(df["ort120"].notna())
    for n in ILERI:
        df[f"i{n}"] = usd.shift(-n) / usd - 1
    return df


def fark(gosterge: pd.Series, ileri: pd.Series) -> float | None:
    m = gosterge.notna() & ileri.notna()
    g, i = gosterge[m].astype(bool), ileri[m]
    if g.sum() == 0:
        return None
    return float(i[g].mean() - i.mean())


def kume_sayisi(g: pd.Series) -> int:
    g = g.fillna(False).astype(bool)
    return int((g & ~g.shift(1, fill_value=False)).sum())


def rastgele_a(df: pd.DataFrame, rng) -> float | None:
    m = df["ucuz"].notna()
    g = df.loc[m, "ucuz"].astype(bool).to_numpy()
    ileri = df.loc[m, "i24"]
    gercek = fark(pd.Series(g, index=ileri.index), ileri)
    n = len(g)
    if gercek is None or n <= 2 * MIN_KAYMA_AY:
        return None
    sonuc = []
    for _ in range(RASTGELE):
        k = int(rng.integers(MIN_KAYMA_AY, n - MIN_KAYMA_AY))
        f = fark(pd.Series(np.roll(g, k), index=ileri.index), ileri)
        if f is not None:
            sonuc.append(f)
    return float(np.mean(np.array(sonuc) < gercek)) if sonuc else None


def bolum_a(usd: pd.Series) -> list[str]:
    df = endeks_tablosu(usd)
    rng = np.random.default_rng(2026)
    f = {n: fark(df["ucuz"], df[f"i{n}"]) for n in ILERI}
    yzd = rastgele_a(df, rng)
    olc = df["ucuz"].notna() & df["i24"].notna()
    n_ucuz = int(df.loc[olc, "ucuz"].astype(bool).sum())
    kume = kume_sayisi(df.loc[olc, "ucuz"])
    karar = sinif(f[24] is not None and f[24] > 0, yzd)
    if n_ucuz < 12 or kume < 2:
        karar = f"{karar} (kanıt yetersiz: {n_ucuz} ay, {kume} küme; en çok izlemede)"
        if karar.startswith("CANLIYA"):
            karar = karar.replace("CANLIYA ADAY", "İZLEMEDE", 1)

    def ort(g, n):
        m = g.notna() & df[f"i{n}"].notna()
        s = df.loc[m & g.fillna(False).astype(bool), f"i{n}"]
        return (f"{_y(s.mean())} ({len(s)} ay, pozitif {_y(float((s > 0).mean()) if len(s) else None, False)})"
                if len(s) else "–")

    tum = {n: df[f"i{n}"].dropna() for n in ILERI}
    son = df.iloc[-1]
    s60 = son["usd"] / son["ort60"] - 1 if pd.notna(son["ort60"]) else None
    s120 = son["usd"] / son["ort120"] - 1 if pd.notna(son["ort120"]) else None
    return [
        f"A) BIST 100 dolar ucuzluk (ön kayıt dolar_ucuzluk_endeks): {karar}; 24 ay farkı {_y(f[24])}, "
        f"rastgele kaydırma yüzdeliği {_y(yzd, False)}.",
        f"A) Ucuz aydan (60 ay ort. %25+ altı) sonra dolar getirisi: 12 ay {ort(df['ucuz'], 12)}, 24 ay {ort(df['ucuz'], 24)}, "
        f"36 ay {ort(df['ucuz'], 36)}. Tüm aylar: 12 ay {_y(tum[12].mean())}, 24 ay {_y(tum[24].mean())}, 36 ay {_y(tum[36].mean())}.",
        f"A) Bilgi: zirvenin %50+ altı -> 24 ay {ort(df['ucuz_zirve'], 24)}; 120 ay ort. %25+ altı -> 24 ay {ort(df['ucuz120'], 24)}. "
        f"Ucuz ay kümesi {kume} (örtüşen pencereler, bağımsız dönem az).",
        f"A) Bugün ({df.index[-1]:%Y-%m}): 60 ay ortalamasına göre {_y(s60)}, 120 ay ortalamasına göre {_y(s120)}, "
        f"zirveden {_y(son['usd'] / son['zirve'] - 1)}; ucuz sinyali {'AÇIK' if son['ucuz'] is True or son['ucuz'] == 1 else 'kapalı'}. "
        f"Veri Yahoo ay sonu {df.index[0]:%Y-%m} – {df.index[-1]:%Y-%m}.",
    ]


def _yahoo_usd() -> pd.Series:
    from src.dusus_toparlanma import _veri
    return _veri()


# ---------- B: hisse ----------
def ucuzluk(kapanis: pd.DataFrame, usd: pd.Series) -> pd.DataFrame:
    p = kapanis.div(usd, axis=0)
    ort = p.shift(1).rolling(PENCERE, min_periods=MIN_HAFTA).mean()
    return p / ort


def secimler(oran: pd.DataFrame, tutar_ort: pd.DataFrame, kapanis: pd.DataFrame, tarihler, likit_evren) -> tuple[dict, dict]:
    sec, evrenler = {}, {}
    for t in tarihler:
        ev = likit_evren(tutar_ort, kapanis, t, 100)
        o = oran.loc[t, ev].dropna()
        evrenler[t] = list(o.index)
        sec[t] = list(o.nsmallest(N_HISSE).index)
    return sec, evrenler


def sektor_esli(sec: dict, evrenler: dict, harita: dict, rng) -> dict:
    out = {}
    for t, s in sec.items():
        ev = evrenler[t]
        kalan = [k for k in ev if k not in s]
        yeni = []
        for k in s:
            sk = harita.get(k)
            aday = [x for x in kalan if sk is not None and harita.get(x) == sk and x not in yeni]
            havuz = aday or [x for x in kalan if x not in yeni] or [x for x in ev if x not in yeni]
            if havuz:
                yeni.append(havuz[int(rng.integers(len(havuz)))])
        out[t] = yeni
    return out


def main() -> int:
    import borsapy as bp

    from src import adil_test as at
    from src import dogruluk as dg
    from src import model_testi as mt
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src import veri_kopyasi as vk
    from src import vergi
    from src.temel_skor import kurallari_oku

    for ad in ("dolar_ucuzluk_endeks", "dolar_ucuzluk_hisse"):
        if not dg.kayitli_mi(ad):
            print(f"[hata] {ad} için ön kayıt yok", file=sys.stderr)
            return 1
    gun = date.today().isoformat()
    (KOK / "raporlar").mkdir(exist_ok=True)
    ozet: list[str] = []

    try:
        ozet += bolum_a(_yahoo_usd())
    except Exception as e:
        ozet.append(f"A) VERİ HATASI: {type(e).__name__}: {e}")

    kural = kurallari_oku()["geri_test"]

    def _fiyat_indir():   # model_testi ile birebir aynı üretici: aynı kopya dosyasını paylaşır
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, VERI_BAS)
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    def _yok():
        raise RuntimeError("sektör haritası kopyası yok (model_testi koşusu gerekir)")

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    faiz, fon_kod, fon, _altin = vk.al("model_diger", lambda: mt._faiz_fon_altin(bp, kural))[0]
    usd_g = vk.al("kur_usd", lambda: at._gunluk_haftalik(bp.FX("USD").history(start=VERI_BAS)["Close"]))[0]
    try:
        harita = vk.al("model_mali", _yok)[0][2] or {}
    except Exception as e:
        print(f"[uyari] {e}", file=sys.stderr)
        harita = {}

    st.CIKISLAR.update(paket["cikislar"])
    endeks = paket["endeks"]
    endeks = endeks[endeks.index <= ANA[1]]
    idx = endeks.index
    fiyatlar = {k: v[v.index <= ANA[1]] for k, v in paket["fiyatlar"].items() if len(v)}
    kapanis = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx)
    tutar = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx, columns=kapanis.columns)
    tutar_ort = tutar.rolling(26, min_periods=13).mean()
    katki = paket["katki"].reindex(index=idx, columns=kapanis.columns).fillna(0.0)
    tufe = paket["enflasyon"].reindex(idx, method="ffill")
    usd = usd_g.reindex(idx, method="ffill") if usd_g is not None else None
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    if usd is None or usd.loc[BILGI[0]:].isna().any() or fon_r.loc[BILGI[0]:].isna().any():
        ozet.append("B) VERİ HATASI: USD ya da fon serisi eksik, sonuç yok.")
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

    oran = ucuzluk(kapanis, usd)
    tarihler = at.dengeleme_tarihleri(idx, BILGI[0], ANA[1], aylar=(1, 4, 7, 10))
    sec, evrenler = secimler(oran, tutar_ort, kapanis, tarihler, at.likit_evren)
    deger = at.portfoy(R, sec, fon_r)
    olc = {d: at.olc(deger, tufe, a, b) for d, (a, b) in (("ana", ANA), ("bilgi", BILGI))}
    bist_o = at.olc(bist, tufe, *ANA)
    tufe_y = at.yillik(tufe, *ANA)
    y_ana = olc["ana"].get("yillik")
    usd_y = at.yillik(deger / usd, *ANA)

    rng = np.random.default_rng(2026)
    r1, r2 = [], []
    sec_ana = {t: s for t, s in sec.items() if t >= ANA[0] - pd.Timedelta(days=7)}
    ev_ana = {t: evrenler[t] for t in sec_ana}
    for _ in range(RASTGELE):
        rs = {t: list(rng.choice(ev, size=min(N_HISSE, len(ev)), replace=False)) for t, ev in ev_ana.items() if ev}
        r1.append(at.yillik(at.portfoy(R, rs, fon_r), *ANA))
        r2.append(at.yillik(at.portfoy(R, sektor_esli(sec_ana, ev_ana, harita, rng), fon_r), *ANA))
    deger_ana = at.portfoy(R, sec_ana, fon_r)
    y_ana2 = at.yillik(deger_ana, *ANA)
    yzd1 = float(np.mean([x < y_ana2 for x in r1 if x is not None]))
    yzd2 = float(np.mean([x < y_ana2 for x in r2 if x is not None]))
    k1 = y_ana2 is not None and bist_o.get("yillik") is not None and y_ana2 > bist_o["yillik"] and tufe_y is not None and y_ana2 > tufe_y
    karar = sinif(k1, min(yzd1, yzd2))
    ort_ev = np.mean([len(v) for v in ev_ana.values()])
    sektorlu = np.mean([harita.get(k) is not None for s in sec_ana.values() for k in s]) if harita else 0.0
    ozet += [
        f"B) Dolar bazında ucuz 10 hisse (ön kayıt dolar_ucuzluk_hisse): {karar}; 2016-2025 yıllık {_y(y_ana2)} "
        f"(BIST 100 TG {_y(bist_o.get('yillik'))}, TÜFE {_y(tufe_y)}), rastgele yüzdelik {_y(yzd1, False)}, "
        f"sektör eşli {_y(yzd2, False)}.",
        f"B) Rastgele ortanca {_y(float(np.nanmedian([x for x in r1 if x is not None])))}, sektör eşli ortanca "
        f"{_y(float(np.nanmedian([x for x in r2 if x is not None])))}; en büyük düşüş {_y(olc['ana'].get('dusus'))} "
        f"(BIST 100 {_y(bist_o.get('dusus'))}); dolar bazlı yıllık {_y(usd_y)}.",
        f"B) Bilgi 2013-07 – 2015 (borsadan çıkanlar yok, hayatta kalma yanlılığı): yıllık {_y(olc['bilgi'].get('yillik'))}.",
        f"B) {len(sec_ana)} karar günü (çeyreklik), ortalama evren {ort_ev:.0f} hisse; seçilenlerin %{sektorlu*100:.0f}'inin sektörü biliniyor. "
        f"Son seçim ({max(sec):%Y-%m}): {', '.join(sec[max(sec)])}.",
        f"B) Veri: sabit kopya fiyat paketi (borsadan çıkanlar 2015 sonundan), USD borsapy, fon {fon_kod or 'politika faizi %85'}; "
        f"maliyet %0,4, temettü dahil.",
    ]
    return _yaz(ozet, gun, vk)


def _yaz(ozet: list[str], gun: str, vk) -> int:
    ozet = ozet + [vk.satir(), "Canlıya onaysız geçmez. Yatırım tavsiyesi değildir."]
    (KOK / "raporlar" / f"dolar_ucuzluk_ozet_{gun}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
