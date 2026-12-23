"""Geniş sepet testi (ön kayıt: config/on_kayit.yaml, genis_sepet, 23.12.2026). TEK KOŞU, varyant yok.

Soru: ucuz ve kârlı 25 likit hisse, aynı havuzdan rastgele ve sektör eşli rastgele 25 hisseden iyi mi?
Veri src/genis_kur.py kapısından geçmezse test çalışmaz.

    python -m src.genis_sepet_testi        -> özet (ekrana ve raporlar/genis_sepet_ozet_<tarih>.txt)
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from src import adil_kiyas_testi as ak
from src import adil_test as at
from src import genis_kur as gk
from src import genis_veri as gv
from src import tms29

TEST_ADI = "genis_sepet"
N, SEKTOR_EN_COK, ADET, TOHUM = 25, 5, 500, 2026
MALIYETLER = (0.004, 0.009)
BAS, BIT = pd.Timestamp("2016-04-01"), pd.Timestamp("2026-12-18")
DONEMLER = (("2016-2020", BAS, pd.Timestamp("2020-12-31")), ("2021-2026", pd.Timestamp("2021-01-01"), BIT))
SONRA_2024 = ("2024-2026", pd.Timestamp("2024-01-01"), BIT)
FON_UCRETI, GERI_SINIR = 0.0052, 0.03
KTV_VERGI, MEVDUAT_VERGI = 0.175, 0.15
FINANS_EN_AZ = 5


# ----------------------------------------------------------------- kural
def puanla(d: pd.DataFrame) -> pd.Series:
    """d: net, oz, pd, finans. Zarar eden ve özkaynağı eksi olan yok. Puan = yarısı ucuzluk (PD/DD ve F/K sırası), yarısı
    özkaynak kârlılığı sırası; finans şirketleri kendi içinde sıralanır (5'ten azsa herkesle)."""
    d = d[(d["net"] > 0) & (d["oz"] > 0) & (d["pd"] > 0)]
    grup = d["finans"].astype(bool)
    if grup.sum() < FINANS_EN_AZ:
        grup = pd.Series(False, index=d.index)
    sira = lambda s: s.groupby(grup).rank(pct=True)
    ucuz = (sira(-(d["pd"] / d["oz"])) + sira(-(d["pd"] / d["net"]))) / 2
    return (0.5 * ucuz + 0.5 * sira(d["net"] / d["oz"])).rename("puan")


def sec(puan: pd.Series, sektor: dict, likit_sira: list[str], n: int = N, en_cok: int = SEKTOR_EN_COK) -> list[str]:
    """En yüksek puanlı n hisse, sektörden en çok en_cok; eşit puanda daha likit olan önce."""
    yer = {k: i for i, k in enumerate(likit_sira)}
    out, say = [], {}
    for k in sorted(puan.index, key=lambda x: (-round(float(puan[x]), 12), yer[x])):
        s = sektor[k]
        if say.get(s, 0) < en_cok:
            say[s] = say.get(s, 0) + 1
            out.append(k)
            if len(out) == n:
                break
    return out


def sektor_esli(secim: list[str], havuz: list[str], sektor: dict, rng) -> list[str]:
    out = []
    say = pd.Series([sektor[k] for k in secim]).value_counts()
    for s, a in say.items():
        out += list(rng.choice([k for k in havuz if sektor[k] == s], size=int(a), replace=False))
    return out


# ----------------------------------------------------------------- dört dilimli portföy
def dilimler(tarihler: list[pd.Timestamp]) -> list[list[pd.Timestamp]]:
    """Dört dilim: hepsi ilk karar günü kurulur, sonra her biri yılda bir kendi ayında yenilenir."""
    ilk = tarihler[0]
    return [[ilk] + [t for t in tarihler[1:] if t.month == a] for a in gv.AYLAR]


def portfoy(R, secim: dict, nakit, maliyet: float) -> pd.Series:
    s = [at.portfoy(R, {t: secim[t] for t in d}, nakit, maliyet) for d in dilimler(sorted(secim))]
    return pd.concat([x / x.iloc[0] * (1 - maliyet / 2) for x in s], axis=1).mean(axis=1)


def rastgele(R, secim: dict, cek, nakit, rng, adet: int = ADET) -> list[pd.Series]:
    """Her dilimin her yenilemesinde bağımsız çekim; masrafsız (strateji de masrafsız kıyaslanır)."""
    out = []
    for _ in range(adet):
        s = []
        for d in dilimler(sorted(secim)):
            x = at.portfoy(R, {t: cek(t, rng) for t in d}, nakit, 0.0)
            s.append(x / x.iloc[0])
        out.append(pd.concat(s, axis=1).mean(axis=1))
    return out


# ----------------------------------------------------------------- getiri ve rakipler
def getiriler(v: gk.Veri) -> pd.DataFrame:
    """Haftalık toplam getiri (temettü net %85), işlem boşluğu sonrası ilk haftada duruş boyunca değişim."""
    r = ak.bosluklu_getiri(v.duz)
    k = pd.DataFrame({c: v.f["temettu"].get(gk.yeni_ad(c), pd.Series(dtype=float)) for c in v.duz.columns})
    k = k.reindex(r.index).fillna(0.0).clip(0, 0.15)
    return (1 + r) * (1 + 0.85 * k) - 1


def cikislar(v: gk.Veri) -> dict[str, pd.Timestamp]:
    son = v.hk[v.kodlar].apply(lambda s: s.last_valid_index())
    return {k: t for k, t in son.items() if k not in gv.AD_DEGISTI and t < v.hk.index[-1] - pd.Timedelta(days=30)}


def elde(r: pd.DataFrame, cik: dict, nakit: pd.Series, ayrilis: float) -> pd.DataFrame:
    a = at.tutma_getirisi(r, {k: t for k, t in cik.items() if k in gv.BIRLESTI}, nakit, 0.0)
    b = {k: t for k, t in cik.items() if k not in gv.BIRLESTI}
    c = at.tutma_getirisi(r[list(b)], b, nakit, ayrilis)
    a[list(b)] = c
    return a


def _hafta(s, idx) -> pd.Series:
    s = pd.Series(np.asarray(s, dtype=float), index=pd.DatetimeIndex(pd.to_datetime(s.index)).tz_localize(None))
    return s.resample("W-FRI").last().reindex(idx, method="ffill")


def rakip_serileri(v: gk.Veri, r: pd.DataFrame) -> dict[str, pd.Series]:
    """Temettülü BIST 100, BIST 30 fonu (temettülü BIST 30 - yılda %0,52), KTV (verisi yokken mevduat)."""
    idx, s = v.hk.index, v.f["seri"]
    kat = pd.DataFrame({c: v.f["temettu"].get(gk.yeni_ad(c), pd.Series(dtype=float)) for c in v.duz.columns}).reindex(idx).fillna(0.0).clip(0, 0.15)
    out = {}
    for ad, fiyat, tr, n in (("BIST 100", "XU100", "XU100TR", 100), ("BIST 30 fonu", "XU030", "XU030TR", 30)):
        g = _hafta(s[fiyat], idx).pct_change(fill_method=None)
        w = v.ort[v.kodlar].where(v.duz.notna())
        w = w.where(w.rank(axis=1, ascending=False) <= n)
        d = (w.div(w.sum(axis=1), axis=0).shift(1).fillna(0.0) * kat).sum(axis=1) * 0.85
        tahmin = (1 + g) * (1 + d) - 1
        t = _hafta(s[tr], idx).pct_change(fill_method=None)
        t = t.where(idx > pd.DatetimeIndex(pd.to_datetime(s[tr].index)).tz_localize(None)[0] + pd.Timedelta(days=7))
        x = t.fillna(tahmin).fillna(0.0)
        if ad.endswith("fonu"):
            x = (1 + x) * (1 - FON_UCRETI) ** (1 / 52) - 1
        out[ad] = x
    f = pd.read_csv(gv.KOK / "data" / "faiz_evds.csv", parse_dates=["Tarih"]).set_index("Tarih")["mevduat"].dropna()
    m = (f / 100).reindex(f.index.union(idx)).ffill().reindex(idx) * (1 - MEVDUAT_VERGI)
    m = (1 + m / 4) ** (1 / 13) - 1
    ktv = _hafta(s["KTV"], idx).pct_change(fill_method=None)
    ktv = ktv.where(idx > pd.DatetimeIndex(pd.to_datetime(s["KTV"].index)).tz_localize(None)[0] + pd.Timedelta(days=7))
    out["KTV / mevduat"] = (ktv * (1 - KTV_VERGI)).fillna(m).fillna(0.0)
    return out


# ----------------------------------------------------------------- karar (ön kayıt)
def karar(yuzdelik: float, gecer: bool) -> str:
    if yuzdelik >= 0.95 and gecer:
        return "CANLIYA ADAY"
    if yuzdelik >= 0.90:
        return "İZLEMEDE (dondurulur, 12 ay izlenir)"
    return "ELENDİ"


def _y(x) -> str:
    return "–" if x is None or pd.isna(x) else f"%{x*100:.1f}"


def main() -> int:
    from src import bugunku_sepet as bs
    from src import dogruluk as dg

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] ön kayıt yok", file=sys.stderr)
        return 1
    v = gk.Veri()
    kayit: list[str] = []
    if not gk.kapi(v, kayit.append):
        print("VERİ KAPISI KALDI, test koşmadı.\n" + "\n".join(kayit))
        return 1
    sektor = gk.sektorler(v)
    r, cik = getiriler(v), cikislar(v)
    rk = rakip_serileri(v, r)
    nakit = rk["KTV / mevduat"]
    havuz, secim, hep = {}, {}, {}
    for t in v.ev:
        if t >= BIT:
            continue
        d = v.kesit(t)
        hep[t] = list(d.index[d["fiyat"]])          # rakip: bilançosuna bakılmadan aynı 100 hisse
        p = puanla(d[d["tam"]])
        havuz[t], secim[t] = list(p.index), sec(p, sektor, v.ev[t])
    R = elde(r, cik, nakit, -0.30)
    yil = lambda s, a, b: at.yillik(s, a, b)
    son = {}
    for m in (0.0,) + MALIYETLER:
        son[m] = portfoy(R, secim, nakit, m)
    esit = {m: portfoy(R, hep, nakit, m) for m in MALIYETLER}
    bas = son[0.0].index[0]
    seri = {ad: (1 + x[x.index > bas]).cumprod() for ad, x in rk.items()}
    seri = {ad: pd.concat([pd.Series({bas: 1.0}), s]) for ad, s in seri.items()}

    rng = np.random.default_rng(TOHUM)
    ra = rastgele(R, secim, lambda t, g: list(g.choice(havuz[t], size=len(secim[t]), replace=False)), nakit, rng)
    rs = rastgele(R, secim, lambda t, g: sektor_esli(secim[t], havuz[t], sektor, g), nakit, rng)
    ys = yil(son[0.0], bas, BIT)
    ya, ye = (np.array([yil(x, bas, BIT) for x in z]) for z in (ra, rs))
    pa, pe = float((ya < ys).mean()), float((ye < ys).mean())
    yuzdelik = min(pa, pe)

    satir, gecer = [], True
    for m in MALIYETLER:
        s = yil(son[m], bas, BIT)
        for ad in ("eşit 100", "BIST 100", "BIST 30 fonu"):
            z = esit[m] if ad == "eşit 100" else seri[ad]
            ok = s > yil(z, bas, BIT)
            geri = min(yil(son[m], max(a, bas), b) - yil(z, max(a, bas), b) for _, a, b in DONEMLER)
            gecer &= ok and geri >= -GERI_SINIR
            satir.append(f"masraf {_y(m)} {ad}: sepet {_y(s)}, rakip {_y(yil(z, bas, BIT))}, kötü dönemde fark {geri*100:+.1f} puan -> {'geçti' if ok and geri >= -GERI_SINIR else 'KALDI'}")
    bugun = bs.seri(v, R, nakit)
    tablo = {"Geniş sepet (%0,4)": son[0.004], "Geniş sepet (%0,9)": son[0.009], "Eşit 100 (%0,4)": esit[0.004], **seri,
             "Bugünkü sepet kuralı (yaklaşık, %0,4)": bugun}
    ayr = {a: yil(portfoy(elde(r, cik, nakit, a), secim, nakit, 0.004), bas, BIT) for a in (0.0, -1.0)}
    devir = np.mean([1 - len(set(secim[a]) & set(secim[b])) / N for d in dilimler(sorted(secim)) for a, b in zip(d, d[1:])])
    fark = (son[0.004].iloc[::26].pct_change() - seri["BIST 30 fonu"].reindex(son[0.004].index).iloc[::26].pct_change()).dropna()
    oz = [f"KARAR: {karar(yuzdelik, gecer)}",
          f"Rastgele yüzdelik %{pa*100:.1f} (ortanca {_y(np.median(ya))}), sektör eşli %{pe*100:.1f} (ortanca {_y(np.median(ye))}); karar sayısı %{yuzdelik*100:.1f}. Sepet masrafsız {_y(ys)}.",
          "Şartlar: " + ("hepsi tuttu" if gecer else "tutmadı"), *satir,
          f"{'':38s} yıllık | " + " | ".join(a for a, *_ in DONEMLER + (SONRA_2024,)) + " | en büyük düşüş | oynaklık"]
    for ad, s in tablo.items():
        s = s.dropna()
        oz.append(f"{ad:38s} {_y(yil(s, bas, BIT))} | " + " | ".join(_y(yil(s, max(a, bas), b)) for _, a, b in DONEMLER + (SONRA_2024,))
                  + f" | {_y(at.en_buyuk_dusus(s, bas, BIT))} | {_y(s.pct_change().std() * 52 ** 0.5)}")
    oz += [f"Borsadan çıkış varsayımı: -%30 ana; 0 ile {_y(ayr[0.0])}, -%100 ile {_y(ayr[-1.0])} (%0,4 masraf).",
           f"Yılda değişen hisse {_y(devir)}; havuz ortalama {np.mean([len(x) for x in havuz.values()]):.0f} hisse, sepet {np.mean([len(x) for x in secim.values()]):.1f}; altı aylık dönemlerin {_y(float((fark > 0).mean()))} kadarında BIST 30 fonunun önünde ({len(fark)} dönem).",
           f"Dönem {bas.date()} - {son[0.004].index[-1].date()}, {len(secim)} karar günü. " + kayit[-1],
           f"Enflasyon (TÜFE, Mart 2016 - Eylül 2026) yıllık {_y((tms29.carpan((2026, 3), (2016, 1)) or np.nan) ** (1 / 10.5) - 1)}.",
           f"Son sepet ({max(secim).date()}): " + ", ".join(secim[max(secim)]),
           "Yatırım tavsiyesi değildir."]
    (gv.KOK / "raporlar").mkdir(exist_ok=True)
    (gv.KOK / "raporlar" / f"genis_sepet_ozet_{date.today().isoformat()}.txt").write_text("\n".join(oz) + "\n", encoding="utf-8")
    print("\n".join(oz))
    return 0


if __name__ == "__main__":
    sys.exit(main())
