"""Model doğrulama testi (ön kayıt: config/on_kayit.yaml, model_testi, 12.12.2026).

A) Canlı 1-5 skorun kendisi (src/temel_skor, değiştirilmeden) o gün bilinen veriyle, canlı karar zinciriyle.
B) Düşen bıçak kuralı kuralın kurulmadığı yıllarda (2020 öncesi).
C) Skor ayarları (ağırlık x eşik x sepet = 100 aday): seçim 2021 öncesi, sınav 2021-2025, eşik %99.
D) Sektör rotasyonu (K sektör x N hisse x iki çıkış = 8 aday): aynı bölünme.
H, P (model_testi_ek): çekirdek-uydu ve kâr sürprizi. Q, R, L (model_testi_ek2): istikrarlı kâr + düşen borç,
eşikli dengeleme, düşük oynaklık. V, B (dagilim_ek): oynaklığa göre ve erken boğa dağılımı.

Çıktı: raporlar/model_testi_ozet_<tarih>.txt (kısa) ve raporlar/model_testi_<tarih>.md.
Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import math
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_test as at
from src import agirlik_testi as ag
from src import temel_skor as ts
from src import temel_test as tt

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "model_testi"
VERI_BAS = "2008-01-01"
SECIM_BAS, SECIM_BIT = pd.Timestamp("2010-07-01"), pd.Timestamp("2020-12-31")
SINAV_BAS, BIT = pd.Timestamp("2021-01-01"), pd.Timestamp("2025-12-31")
A_BAS = pd.Timestamp("2015-01-01")
BICAK_BIT = pd.Timestamp("2019-12-31")      # bıçak kuralı 2020-2025 ile kuruldu; öncesi bağımsız
MALI_BAS = (2009, 1)
KAPSAM_ESIK = 0.70
LIKIT, GENIS, LIKIT30 = 100, 250, 30
ESIK_CANLI = 3.5
SEPET_CANLI = (6, 4)
SECIM_MIN_YIL = 3
BECERI_A, BECERI_CD = 0.95, 0.99
GRUPLAR = ("degerleme", "kalite", "bilanco", "trend_goreceli_guc", "asagi_yon_riski")
AGIRLIKLAR = {
    "W0 canlı oranlar": (0.20, 0.20, 0.15, 0.15, 0.10),
    "W1 değer": (0.35, 0.20, 0.15, 0.15, 0.15),
    "W2 kalite": (0.15, 0.35, 0.20, 0.15, 0.15),
    "W3 trend": (0.15, 0.15, 0.15, 0.40, 0.15),
    "W4 eşit": (0.20, 0.20, 0.20, 0.20, 0.20),
}
ESIKLER = (3.0, 3.25, 3.5, 3.75, 4.0)
SEPETLER = {5: (3, 2), 10: (6, 4), 15: (9, 6), 20: (12, 8)}
SEKTOR_K, SEKTOR_N, SEKTOR_MIN_UYE, SEKTOR_SKOR_MIN = (2, 3), (1, 2), 3, 3.0
CIKIS_KONTROL = 4          # hafta
HEDEF_FARK = 0.20          # E1: TÜFE + 20 puan ve BIST 100 + 20 puan
E2_ILK = 3


# ----------------------------------------------------------------- fiyat ölçüleri (haftalık)
def fiyat_olculeri(kapanis: pd.DataFrame, endeks: pd.Series) -> dict[str, pd.DataFrame]:
    """Canlı metriklerin haftalık karşılıkları (0/1 bayraklar float)."""
    gg26 = kapanis.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    ema40 = kapanis.ewm(span=40, adjust=False, min_periods=30).mean()
    sma10 = kapanis.rolling(10, min_periods=8).mean()
    sma40 = kapanis.rolling(40, min_periods=30).mean()
    zirve = kapanis > kapanis.shift(1).rolling(52, min_periods=40).max()
    kesim = (sma10 > sma40) & (sma10.shift(1) <= sma40.shift(1))
    return {
        "gg26": gg26,
        "getiri26": kapanis.pct_change(26, fill_method=None),
        "ema_ustu": (kapanis > ema40).astype(float).where(ema40.notna()),
        "ort_ustu": (kapanis > sma40).astype(float).where(sma40.notna()),
        "zirve": zirve.astype(float).rolling(8, min_periods=1).max(),
        "golden": kesim.astype(float).rolling(8, min_periods=1).max(),
        "oynaklik": kapanis.pct_change(fill_method=None).rolling(52, min_periods=26).std() * math.sqrt(52),
    }


def _f(df: pd.DataFrame, t, k):
    try:
        v = df.at[t, k]
    except KeyError:
        return None
    return None if v is None or pd.isna(v) else float(v)


def son4_faaliyet(v: dict, y: int, c: int) -> list[float]:
    qs = [tt.onceki(y, c, i) for i in range(4)]
    try:
        d = [ag._tek_ceyrek_hedefte(v, "faaliyet", q, q) for q in qs] if v.get("faaliyet") else [None]
    except Exception:
        return []
    return [x for x in d] if all(x is not None for x in d) else []


def metrik(kod: str, t, v: dict, y: int, c: int, pdg: float | None, fo: dict, verim: pd.DataFrame,
           sektor: str | None) -> dict:
    """Canlı skorun girdi sözlüğü (src/metrikler.topla karşılığı), t günü bilinen veriyle."""
    g = tt.gostergeler(v, y, c, pdg)
    satis, faal, amort = tt.ttm(v, "satis", y, c), tt.ttm(v, "faaliyet", y, c), tt.ttm(v, "amortisman", y, c)
    favok = faal + abs(amort) if faal is not None and amort is not None else None
    ema, ort = _f(fo["ema_ustu"], t, kod), _f(fo["ort_ustu"], t, kod)
    s = (sektor or "").lower()
    return {
        **{k: g.get(k) for k in ("fk", "pddd", "fd_favok", "roe", "nakit_donusumu", "net_borc_favok", "cari_oran",
                                 "esas_faaliyet_payi", "reel_kar_degisim")},
        "favok_marji": favok / satis if favok is not None and satis else None,
        "temettu_verimi": _f(verim, t, kod),
        "goreceli_guc_26h": _f(fo["gg26"], t, kod),
        "ema40h_ustunde": None if ema is None else bool(ema),
        "zirve_kirilimi": bool(_f(fo["zirve"], t, kod) or 0),
        "golden_cross": bool(_f(fo["golden"], t, kod) or 0),
        "yillik_oynaklik": _f(fo["oynaklik"], t, kod),
        "faaliyet_kari_son4": son4_faaliyet(v, y, c),
        "sektor_grubu": sektor, "sektor": sektor, "banka": "banka" in s,
        # geçmişte yok: canlı kod eksik grubu nötr (3) sayar
        "ortalama_hacim_tl": None, "altman_z": None, "hedef_dagilimi": None, "fon_yabanci_puani": None,
        "yabanci_payi_degisim_3ay": None, "yabanci_payi_degisim_1ay": None, "hedef_revizyon": None,
        "makro_sektor_puani": None, "kirmizi_bayraklar": [],
        "_ort_ustu": ort,
    }


def kesit_skor(t, evren: list[str], mali: dict, pay: dict, kapanis: pd.DataFrame, fo: dict, verim: pd.DataFrame,
               harita: dict, kurallar: dict) -> pd.DataFrame:
    """Evrendeki her hisse için canlı skor (temel_skor.degerlendir), grup puanları, bıçak ve spekülatif."""
    y, c = tt.aciklanmis_son_ceyrek(t.date())
    son = kapanis.ffill().iloc[-1]
    ms = {}
    for k in evren:
        p = pay.get(k)
        pdg = float(kapanis.at[t, k] / son[k] * p) if p and pd.notna(kapanis.at[t, k]) and son.get(k) else None
        ms[k] = metrik(k, t, mali.get(k) or {}, y, c, pdg, fo, verim, harita.get(k))
    df = pd.DataFrame.from_dict(ms, orient="index")
    gp = ts.goreceli_puanlar(df, min_grup=kurallar.get("skor", {}).get("sektor_ici_min_hisse", 5))
    satir = []
    for k in evren:
        r = ts.degerlendir(k, dict(ms[k]), kurallar, gp.loc[k].to_dict())
        satir.append({"kod": k, "skor": r["skor"], "deger_tuzagi": r["deger_tuzagi"],
                      "veri_yok": bool(r["on_filtre"]) and r["skor"] is None,
                      **{g: r.get(f"p_{g}") for g in GRUPLAR}})
    out = pd.DataFrame(satir).set_index("kod")
    agirlik = kurallar["agirliklar"]
    tam = sum((out[g].fillna(3.0) * agirlik[g]) for g in GRUPLAR) + 3.0 * sum(
        a for g, a in agirlik.items() if g not in GRUPLAR)
    out["kesik"] = out["skor"] < tam / sum(agirlik.values()) - 0.011   # tavan ya da veto uygulandı
    gg = pd.to_numeric(df["goreceli_guc_26h"], errors="coerce")
    kar = pd.to_numeric(df["reel_kar_degisim"], errors="coerce")
    ort = df["_ort_ustu"]
    out["bicak"] = ((gg < 0) & (ort == 0) & (kar < 0)).fillna(False)
    out["spek"] = ((gg > 1.0) & ((out["skor"] < 3) | out["deger_tuzagi"].astype(bool))).fillna(False)
    out["gg26"] = gg
    out["kar_olcumsuz"] = kar.reindex(out.index).isna()   # ön kayıt olcumsuz_kar (14.12.2026)
    for c in ("fk", "pddd", "roe"):
        out[c] = pd.to_numeric(df[c], errors="coerce") if c in df else np.nan
    out["sektor"] = [harita.get(k) for k in out.index] if "sektor" not in out else out["sektor"]
    return out


def ayar_skoru(k: pd.DataFrame, w: tuple) -> pd.Series:
    """Yalnız hesaplanabilen beş grup, ağırlıklar 1'e ölçekli; eksik grup 3; canlı skor kesilmişse en çok 3."""
    w = np.array(w) / sum(w)
    s = sum(k[g].fillna(3.0) * a for g, a in zip(GRUPLAR, w))
    s = s.where(k["skor"].notna())
    return s.where(~k["kesik"].fillna(False), s.clip(upper=3.0))


# ----------------------------------------------------------------- seçim kuralları
def sektor_siniri(sirali: list[str], sektor: pd.Series, en_cok: int | None, mevcut: list[str] | None = None) -> list[str]:
    """Sıralı listeden aynı sektörden en çok en_cok hisse (sektörü bilinmeyen serbest); mevcut sayıma katılır."""
    if not en_cok:
        return list(sirali)
    say: dict = {}
    for x in mevcut or []:
        sk = sektor.get(x)
        if sk:
            say[sk] = say.get(sk, 0) + 1
    out = []
    for x in sirali:
        sk = sektor.get(x)
        if sk:
            if say.get(sk, 0) >= en_cok:
                continue
            say[sk] = say.get(sk, 0) + 1
        out.append(x)
    return out


def uygun_liste(k: pd.DataFrame, skor: pd.Series, esik: float, bicak_haric: bool = True) -> pd.Series:
    skor = skor.reindex(k.index)
    uygun = skor[(skor >= esik) & ~k["spek"].astype(bool)]
    if bicak_haric:
        uygun = uygun[~k.loc[uygun.index, "bicak"].astype(bool)]
    return uygun.dropna().sort_values(ascending=False, kind="mergesort")


def sepet(k: pd.DataFrame, skor: pd.Series, esik: float, kalip: tuple[int, int], likit30: list[str],
          bicak_haric: bool = True, sinir: int | None = None) -> dict[str, float]:
    uygun = uygun_liste(k, skor, esik, bicak_haric)
    if sinir and "sektor" in k:
        uygun = uygun.loc[sektor_siniri(list(uygun.index), k["sektor"], sinir)]
    l30 = set(likit30)
    a = [x for x in uygun.index if x in l30][:kalip[0]]
    b = [x for x in uygun.index if x not in l30][:kalip[1]]
    n = sum(kalip)
    return {x: 1.0 / n for x in a + b}


def adil_ust(k: pd.DataFrame, fiyat: pd.Series) -> pd.Series:
    """Adil değer üst sınırı vekili (ön kayıt model_testi_adil_cikis): sektör F/K %75 ve PD/DD-ROE %75 modelleri."""
    df = k[["sektor", "fk", "pddd", "roe"]].copy()
    df["fiyat"] = fiyat.reindex(df.index)
    fk_ok = df[df["fk"] > 0]
    q_fk = fk_ok.groupby("sektor")["fk"].agg(lambda v: v.quantile(0.75) if len(v) >= SEKTOR_MIN_UYE else np.nan)
    pr = df[(df["pddd"] > 0) & (df["roe"] > 0)].copy()
    pr["oran"] = pr["pddd"] / pr["roe"]
    q_pr = pr.groupby("sektor")["oran"].agg(lambda v: v.quantile(0.75) if len(v) >= SEKTOR_MIN_UYE else np.nan)
    out = {}
    for x, r in df.iterrows():
        m = []
        if pd.notna(r["fiyat"]) and r["fk"] > 0 and pd.notna(q_fk.get(r["sektor"], np.nan)):
            m.append(r["fiyat"] * q_fk[r["sektor"]] / r["fk"])
        if pd.notna(r["fiyat"]) and r["pddd"] > 0 and r["roe"] > 0 and pd.notna(q_pr.get(r["sektor"], np.nan)):
            m.append(r["fiyat"] * q_pr[r["sektor"]] * r["roe"] / r["pddd"])
        out[x] = float(np.median(m)) if m else np.nan
    return pd.Series(out, dtype=float)


def adil_cikisli(tarihler, idx, K: dict, ev100: dict, kapanis: pd.DataFrame, kalip: tuple[int, int],
                 sinir: int | None, mod: str, bit=BIT) -> dict:
    """G: canlı skor sepeti; 4 haftada bir adil üst sınıra ulaşan satılır. mod 'yeni': sıradaki en iyi uygun
    hisse alınır; 'fon': para çeyrek sonuna kadar fonda (ağırlığı boş kalır)."""
    pos = {t: i for i, t in enumerate(idx)}
    secim = {}
    n = sum(kalip)
    for i, t in enumerate(tarihler):
        df = K[t].loc[[x for x in ev100[t] if x in K[t].index]]
        tut = list(sepet(df, df["skor"], ESIK_CANLI, kalip, ev100[t][:LIKIT30], sinir=sinir))
        secim[t] = {x: 1.0 / n for x in tut}
        ust = adil_ust(K[t], kapanis.loc[t])
        sira = list(uygun_liste(df, df["skor"], ESIK_CANLI).index)
        satilan = set()
        son = pos[tarihler[i + 1]] if i + 1 < len(tarihler) else min(len(idx) - 1, idx.searchsorted(bit, "right") - 1)
        for c in range(pos[t] + CIKIS_KONTROL, son, CIKIS_KONTROL):
            fy = kapanis.iloc[c]
            cik = [x for x in tut if pd.notna(ust.get(x)) and pd.notna(fy.get(x)) and fy[x] >= ust[x]]
            if not cik:
                continue
            satilan |= set(cik)
            tut = [x for x in tut if x not in cik]
            if mod == "yeni":
                aday = [x for x in sira if x not in tut and x not in satilan
                        and not (pd.notna(ust.get(x)) and pd.notna(fy.get(x)) and fy[x] >= ust[x])]
                aday = sektor_siniri(aday, df["sektor"], sinir, tut)
                tut += aday[:n - len(tut)]
            secim[idx[c]] = {x: 1.0 / n for x in tut}
    return secim


def sektor_puani(t, evren: list[str], getiri26: pd.DataFrame, harita: dict) -> pd.Series:
    """Sektör puanı: evrendeki üyelerin (en az 3) 26 haftalık getiri ortalaması."""
    s = pd.Series({k: _f(getiri26, t, k) for k in evren}, dtype=float).dropna()
    sek = s.index.map(lambda k: harita.get(k))
    g = s.groupby(sek)
    out = g.mean()[g.size() >= SEKTOR_MIN_UYE]
    return out.drop(labels=[x for x in out.index if not x], errors="ignore").sort_values(ascending=False, kind="mergesort")


def _birikim(toplam: pd.DataFrame, idx, a: int, b: int, k: str) -> float:
    r = toplam.iloc[a + 1:b + 1][k].fillna(0.0)
    return float((1 + r).prod() - 1)


def rotasyon(tarihler, idx, K: dict, sekt: dict, toplam: pd.DataFrame, tufe: pd.Series, bist: pd.Series,
             k_sek: int, n_his: int, cikis: str, bit=BIT) -> dict:
    """Sektör rotasyonu seçimleri: çeyrek kararları + 4 haftada bir çıkış kontrolü (yalnız çıkış olunca kayıt)."""
    pos = {t: i for i, t in enumerate(idx)}
    secim = {}
    for i, t in enumerate(tarihler):
        df = K[t]
        ust = list(sekt[t].index[:k_sek])
        el = []
        for s in ust:
            uy = df[(df["sektor"] == s) & (df["skor"] >= SEKTOR_SKOR_MIN) & ~df["bicak"] & ~df["spek"]]["skor"]
            el += list(uy.sort_values(ascending=False, kind="mergesort").index[:n_his])
        w = 1.0 / (k_sek * n_his)
        secim[t] = {x: w for x in el}
        tut = list(el)
        g = pos[t] + 1
        son = pos[tarihler[i + 1]] if i + 1 < len(tarihler) else min(len(idx) - 1, idx.searchsorted(bit, "right") - 1)
        for c in range(pos[t] + CIKIS_KONTROL, son, CIKIS_KONTROL):
            if c <= g or not tut:
                continue
            ct = idx[c]
            cik = []
            for x in tut:
                if cikis == "E1":
                    r = _birikim(toplam, idx, g, c, x)
                    tu = tufe.iloc[c] / tufe.iloc[g] - 1 if pd.notna(tufe.iloc[g]) and tufe.iloc[g] else None
                    bi = bist.iloc[c] / bist.iloc[g] - 1 if pd.notna(bist.iloc[g]) and bist.iloc[g] else None
                    if tu is not None and bi is not None and r >= tu + HEDEF_FARK and r >= bi + HEDEF_FARK:
                        cik.append(x)
                else:
                    sp = sekt.get(ct)
                    if sp is not None and len(sp) and df.at[x, "sektor"] not in list(sp.index[:E2_ILK]):
                        cik.append(x)
            if cik:
                tut = [x for x in tut if x not in cik]
                secim[ct] = {x: w for x in tut}
    return secim


YOGUN_K, YOGUN_SIRA = (3, 4, 5), ("GG", "AK")


def akis_puani(t, evren: list[str], tutar13: pd.DataFrame, tutar52: pd.DataFrame, harita: dict) -> pd.Series:
    """Para akışı vekili: sektörün 13 haftalık işlem tutarı payı / 52 haftalık payı (en az 3 üye)."""
    a = pd.Series({k: _f(tutar13, t, k) for k in evren}, dtype=float)
    b = pd.Series({k: _f(tutar52, t, k) for k in evren}, dtype=float)
    ok = a.notna() & b.notna() & (b > 0)
    a, b = a[ok], b[ok]
    if a.sum() <= 0 or b.sum() <= 0:
        return pd.Series(dtype=float)
    sek = a.index.map(lambda k: harita.get(k))
    pa, pb = a.groupby(sek).sum() / a.sum(), b.groupby(sek).sum() / b.sum()
    n = a.groupby(sek).size()
    out = (pa / pb)[n >= SEKTOR_MIN_UYE]
    return out.drop(labels=[x for x in out.index if not x], errors="ignore").sort_values(ascending=False, kind="mergesort")


def _en_iyi(df: pd.DataFrame, sektor) -> str | None:
    uy = df[(df["sektor"] == sektor) & (df["skor"] >= SEKTOR_SKOR_MIN) & ~df["bicak"].astype(bool) & ~df["spek"].astype(bool)]
    uy = uy["skor"].dropna()
    return uy.sort_values(ascending=False, kind="mergesort").index[0] if len(uy) else None


def yogun_rotasyon(tarihler, idx, K: dict, sira: dict, toplam: pd.DataFrame, tufe: pd.Series, bist: pd.Series,
                   k_sek: int, bit=BIT) -> dict:
    """F: K sektörden birer hisse; çeyrekte yeniden kurulur; 4 haftada bir hedefe ulaşan satılır ve yerine
    o günkü sıralamada portföyde olmayan en üst sektörün en iyi hissesi alınır (eşit ağırlığa dönülür)."""
    pos = {t: i for i, t in enumerate(idx)}
    secim = {}
    w = 1.0 / k_sek
    for i, t in enumerate(tarihler):
        df = K[t]

        def doldur(tut: dict, gun) -> None:
            sp = sira.get(gun)
            if sp is None:
                return
            dolu = {df.at[x, "sektor"] for x in tut if x in df.index}
            for sk in sp.index:
                if len(tut) >= k_sek:
                    break
                if sk in dolu:
                    continue
                x = _en_iyi(df, sk)
                if x and x not in tut:
                    tut[x] = pos[gun] + 1
                    dolu.add(sk)

        tut: dict[str, int] = {}
        doldur(tut, t)
        secim[t] = {x: w for x in tut}
        son = pos[tarihler[i + 1]] if i + 1 < len(tarihler) else min(len(idx) - 1, idx.searchsorted(bit, "right") - 1)
        for c in range(pos[t] + CIKIS_KONTROL, son, CIKIS_KONTROL):
            ct = idx[c]
            cik = []
            for x, g in tut.items():
                if c <= g:
                    continue
                r = _birikim(toplam, idx, g, c, x)
                tu = tufe.iloc[c] / tufe.iloc[g] - 1 if pd.notna(tufe.iloc[g]) and tufe.iloc[g] else None
                bi = bist.iloc[c] / bist.iloc[g] - 1 if pd.notna(bist.iloc[g]) and bist.iloc[g] else None
                if tu is not None and bi is not None and r >= tu + HEDEF_FARK and r >= bi + HEDEF_FARK:
                    cik.append(x)
            if cik:
                for x in cik:
                    del tut[x]
                eski = set(tut)
                doldur(tut, ct)
                tut = {x: (g if x in eski else c + 1) for x, g in tut.items()}
                secim[ct] = {x: w for x in tut}
    return secim


def rastgele_yogun(secim: dict, tarihler: list, evrenler: dict, rng: np.random.Generator) -> dict:
    """Aynı günlerde aynı sayıda rastgele hisse; değişim günlerinde aynı sayıda rastgele değiştirme."""
    out, tut, onceki, ev, cey = {}, [], [], [], set(tarihler)
    for t in sorted(secim):
        s = list(secim[t])
        if t in cey:
            ev = evrenler.get(t) or []
            tut = list(rng.choice(ev, size=min(len(s), len(ev)), replace=False)) if s and ev else []
        else:
            degis = len(set(onceki) - set(s))
            kalan = list(rng.choice(tut, size=max(0, len(tut) - degis), replace=False)) if tut else []
            aday = [x for x in ev if x not in kalan]
            yeni = list(rng.choice(aday, size=min(len(s) - len(kalan), len(aday)), replace=False)) if aday and len(s) > len(kalan) else []
            tut = kalan + yeni
        onceki = s
        w = next(iter(secim[t].values())) if secim[t] else 0.0
        out[t] = {x: w for x in tut}
    return out


def risk(seri: pd.Series, bas, bit) -> tuple[float | None, float | None]:
    """En büyük düşüş ve yıllık oynaklık (haftalık)."""
    s = seri[(seri.index >= bas) & (seri.index <= bit)].dropna()
    if len(s) < 10:
        return None, None
    return float((s / s.cummax() - 1).min()), float(s.pct_change().dropna().std() * np.sqrt(52))


def rastgele_rotasyon(secim: dict, tarihler: list, evrenler: dict, rng: np.random.Generator) -> dict:
    """Aynı tarihlerde aynı sayıda rastgele hisse; çıkış günlerinde aynı sayıda rastgele hisse satılır."""
    out, tut, cey = {}, [], set(tarihler)
    for t in sorted(secim):
        s = secim[t]
        if t in cey:
            ev = evrenler.get(t) or []
            tut = list(rng.choice(ev, size=min(len(s), len(ev)), replace=False)) if s and ev else []
        else:
            tut = list(rng.choice(tut, size=min(len(s), len(tut)), replace=False)) if s and tut else []
        w = next(iter(s.values())) if s else 0.0
        out[t] = {x: w for x in tut}
    return out


# ---------------- ön kayıt model_testi_ek ve dagilim_ek (12.12.2026)
CEKIRDEK_X = (0.70, 0.80)
UYDU_KALIP = (3, 2)
PEAD_TUT = (8, 13)
PEAD_UST = 0.20
DAG_KONTROL = 4            # hafta
DAG_MIN_KAYMA = 26
BOGA_ADIM, BOGA_KADEME, BOGA_TAVAN = 0.25, 2, 0.90
FK_UCUZ, FK_MIN_GECMIS = 0.30, 12


def cekirdek_uydu(tarihler, K: dict, ev100: dict, tutar_ort: pd.DataFrame, x: float) -> tuple[dict, dict, dict]:
    """(seçimler, çekirdek ağırlıkları, uydu listeleri). Çekirdek: likit 30, işlem tutarı ağırlıklı, payı x."""
    sec, cek, uydu = {}, {}, {}
    n_u = sum(UYDU_KALIP)
    for t in tarihler:
        e30 = ev100[t][:LIKIT30]
        v = tutar_ort.loc[t, e30].fillna(0.0) if e30 else pd.Series(dtype=float)
        c = ({k: x * float(v[k] / v.sum()) for k in e30} if len(v) and v.sum() > 0
             else {k: x / len(e30) for k in e30})
        k_df = K[t].loc[[k for k in ev100[t] if k in K[t].index]]
        u = list(sepet(k_df, K[t]["skor"], ESIK_CANLI, UYDU_KALIP, e30))
        cek[t], uydu[t] = c, u
        sec[t] = birlestir(c, u, (1 - x) / n_u)
    return sec, cek, uydu


def birlestir(cek: dict, uydu: list, pay: float) -> dict:
    w = dict(cek)
    for k in uydu:
        w[k] = w.get(k, 0.0) + pay
    return w


def pead_orani(v: dict, q: tuple[int, int]) -> float | None:
    """Son açıklanan çeyreğin net kârı / bir yıl önceki aynı çeyrek - 1 (ikisi de q sonu TL'si); önceki <= 0 ise None."""
    from src import tms29

    if not v:
        return None
    a = ag._tek_ceyrek_hedefte(v, "net", q, q)
    b = ag._tek_ceyrek_hedefte(v, "net", tms29.onceki(*q, 4), q)
    if a is None or b is None or b <= 0:
        return None
    return float(a / b - 1)


def pead_tarihleri(idx, bas, bit) -> list:
    out, onceki_q = [], None
    for t in idx[(idx >= bas - pd.Timedelta(days=120)) & (idx <= bit)]:
        q = tt.aciklanmis_son_ceyrek(t.date())
        if onceki_q is not None and q != onceki_q and t >= bas:
            out.append(t)
        onceki_q = q
    return out


def pead_secim(tarihler: list, idx, evrenler: dict, mali: dict, tut: int) -> dict:
    """Karar günü: en üst %20 (değişim > 0) eşit pay; tut hafta sonra fona (sonraki karar daha önce değilse)."""
    pos = {t: i for i, t in enumerate(idx)}
    sec = {}
    for j, t in enumerate(tarihler):
        q = tt.aciklanmis_son_ceyrek(t.date())
        oran = pd.Series({k: pead_orani(mali.get(k) or {}, q) for k in evrenler[t]}, dtype=float).dropna()
        n = math.ceil(len(oran) * PEAD_UST) if len(oran) else 0
        ust = oran.sort_values(ascending=False, kind="mergesort").iloc[:n]
        sec[t] = [k for k in ust.index if ust[k] > 0]
        cik = pos[t] + tut
        sonraki = pos[tarihler[j + 1]] if j + 1 < len(tarihler) else len(idx)
        if cik < sonraki and cik < len(idx):
            sec[idx[cik]] = []
    return sec


def dag_hedefleri(idx, taban: dict, carpan: pd.Series | None = None, kademe: pd.Series | None = None,
                  bas=None, bit=None) -> dict:
    """Taban dağılımı (Ocak/Temmuz kararları) + 4 haftalık kontrollerde çarpan (V) ya da kademe (B).
    Hedef yalnız en az 1 puan değişince yazılır."""
    tar_t = sorted(taban)
    out, son = {}, None
    secili = idx[(idx >= tar_t[0]) & (idx <= (bit or idx[-1]))]
    for i, t in enumerate(secili):
        if t not in taban and i % DAG_KONTROL:
            continue
        b = taban[[x for x in tar_t if x <= t][-1]]
        h = dict(b)
        if carpan is not None:
            m = float(carpan.get(t, 1.0))
            h = {"hisse": b["hisse"] * m, "altin": b["altin"], "fon": b["fon"] + b["hisse"] * (1 - m)}
        if kademe is not None:
            hs = min(BOGA_TAVAN, b["hisse"] + BOGA_ADIM * float(kademe.get(t, 0)))
            ek = hs - b["hisse"]
            dis = b["altin"] + b["fon"]
            h = {"hisse": hs, "altin": b["altin"] - ek * b["altin"] / dis if dis else 0.0,
                 "fon": b["fon"] - ek * b["fon"] / dis if dis else 0.0}
        if t in taban or son is None or max(abs(h[k] - son[k]) for k in h) >= 0.01:
            out[t], son = h, h
    return out


def oynaklik_carpani(hisse_r: pd.Series) -> pd.Series:
    vol = hisse_r.rolling(4, min_periods=4).std() * np.sqrt(52)
    uzun = vol.expanding(min_periods=52).mean()
    m = (uzun / vol).where(vol > uzun, 1.0)
    return m.where(uzun.notna() & vol.notna(), 1.0).clip(upper=1.0)


def boga_kademesi(idx, reel: pd.Series, fk_ort: pd.Series, karar: list) -> tuple[pd.Series, int, pd.Series]:
    """(haftalık kademe, sinyal açılma sayısı, sinyal). (a) reel faiz 13 haftada düştü; (c) piyasa F/K'sı
    o güne kadarki çeyreklik ortancaların en ucuz %30'unda (en az 12 çeyrek geçmiş). (b) veri yok, atlandı."""
    a = (reel - reel.shift(13)) < 0
    sinyal, kad, k, acilma, onceki = {}, {}, 0, 0, False
    for t in karar:
        gecmis = fk_ort[fk_ort.index <= t].dropna()
        c = False
        if len(gecmis) > FK_MIN_GECMIS:
            c = bool((gecmis.iloc[:-1] < gecmis.iloc[-1]).mean() <= FK_UCUZ)
        s = bool(a.get(t, False)) and c
        k = min(k + 1, BOGA_KADEME) if s else 0
        acilma += int(s and not onceki)
        onceki = s
        sinyal[t], kad[t] = s, k
    ks = pd.Series(kad).reindex(idx).ffill().fillna(0.0)
    return ks, acilma, pd.Series(sinyal)


def kaydir_seri(s: pd.Series, k: int) -> pd.Series:
    return pd.Series(np.roll(s.to_numpy(), k), index=s.index)


# ---------------- ön kayıt model_testi_ek2 (12.12.2026)
Q_HISSE, Q_TUT = 5, 13
R_ESIK = 0.05
L_ALT, L_AGIRLIK = 0.30, 0.15


def _net_borc(v: dict, q: tuple[int, int], hedef: tuple[int, int]) -> float | None:
    from src import tms29

    b, n = tt._deger(v, "fin_borc", *q), tt._deger(v, "nakit", *q)
    if b is None or n is None or pd.isna(b) or pd.isna(n):
        return None
    k = tms29.carpan(hedef, q) if q != hedef else 1.0
    return float((b - n) * (k if k else 1.0))


def istikrarli_mi(v: dict, q: tuple[int, int]) -> bool:
    """Son 3 çeyreğin her birinde net kâr bir yıl öncekinden yüksek ve net borç q-3'ten q'ya her çeyrek düşüyor."""
    from src import tms29

    if not v:
        return False
    qq = q
    for _ in range(3):
        a = ag._tek_ceyrek_hedefte(v, "net", qq, q)
        b = ag._tek_ceyrek_hedefte(v, "net", tms29.onceki(*qq, 4), q)
        if a is None or b is None or not a > b:
            return False
        qq = tms29.onceki(*qq, 1)
    nb = [_net_borc(v, tms29.onceki(*q, i), q) for i in (3, 2, 1, 0)]
    return None not in nb and all(nb[i + 1] < nb[i] for i in range(3))


def q_secim(tarihler: list, idx, evrenler: dict, mali: dict, K: dict, karar: list) -> dict:
    pos = {t: i for i, t in enumerate(idx)}
    sec = {}
    for j, t in enumerate(tarihler):
        q = tt.aciklanmis_son_ceyrek(t.date())
        gec = [k for k in evrenler[t] if istikrarli_mi(mali.get(k) or {}, q)]
        onceki_k = [x for x in karar if x <= t]
        skor = K[onceki_k[-1]]["skor"] if onceki_k else pd.Series(dtype=float)
        sirali = pd.Series({k: skor.get(k, np.nan) for k in gec}, dtype=float).dropna()
        sirali = sirali.sort_values(ascending=False, kind="mergesort")
        sec[t] = {k: 1.0 / Q_HISSE for k in sirali.index[:Q_HISSE]}
        cik = pos[t] + Q_TUT
        sonraki = pos[tarihler[j + 1]] if j + 1 < len(tarihler) else len(idx)
        if cik < sonraki and cik < len(idx):
            sec[idx[cik]] = {}
    return sec


def esikli_simule(vg: pd.DataFrame, taban: dict, esik: float | None, bas, bit, maliyet: float = 0.004,
                  zorla: set | None = None) -> tuple[pd.Series, list]:
    """Haftalık dağılım. esik None: yalnız taban (Ocak/Temmuz) günlerinde; esik: bir varlık hedeften esik kadar
    sapınca ertesi hafta; zorla: verilen haftalarda (rastgele kıyas). Döndürür (değer serisi, dengeleme sayısı)."""
    idx = vg.index[(vg.index >= bas - pd.Timedelta(days=7)) & (vg.index <= bit)]
    tar = sorted(t for t in taban if t in idx)
    if not tar:
        return pd.Series(dtype=float), []
    w, h, V, n, bekle = None, None, 1.0, [], False
    deger = {}
    for t in idx[idx >= tar[0]]:
        if w is not None:
            r = vg.loc[t].fillna(0.0)
            buyu = {k: w[k] * (1 + r.get(k, 0.0)) for k in w}
            top = sum(buyu.values())
            V *= top
            w = {k: x / top for k, x in buyu.items()} if top else w
        dengele = False
        if t in taban:
            h = taban[t]
            dengele = w is None or (zorla is None and esik is None)
        if zorla is not None:
            dengele = dengele or t in zorla
        elif esik is not None and bekle:
            dengele = True
        if dengele and h is not None:
            if w is not None:
                V *= 1 - maliyet * 0.5 * sum(abs(h[k] - w.get(k, 0.0)) for k in h)
                n.append(t)
            w, bekle = dict(h), False
        elif esik is not None and zorla is None and h is not None and w is not None:
            bekle = max(abs(w[k] - h[k]) for k in h) >= esik - 1e-12
        deger[t] = V
    return pd.Series(deger), n


def dusuk_oynaklik(t, ev: list[str], oyn: pd.DataFrame, k_df: pd.DataFrame) -> tuple[list[str], pd.Series]:
    """(L1 sepeti, likit evrendeki oynaklık puanı 1-5; düşük oynaklık 5)."""
    o = pd.Series({k: _f(oyn, t, k) for k in ev}, dtype=float).dropna()
    haric = set(k_df.index[k_df["spek"].astype(bool) | k_df["bicak"].astype(bool)]) if len(k_df) else set()
    o = o[[k for k in o.index if k not in haric]]
    if o.empty:
        return [], pd.Series(dtype=float)
    pct = o.rank(pct=True)
    puan = 1 + 4 * (1 - pct)
    n = math.ceil(len(o) * L_ALT)
    return list(o.sort_values(kind="mergesort").index[:n]), puan


def ileri(toplam: pd.DataFrame, i: int, hafta: int, k: str) -> float | None:
    if i + 1 + hafta >= len(toplam):
        return None
    r = toplam.iloc[i + 2:i + 2 + hafta][k]
    return float((1 + r.fillna(0.0)).prod() - 1) if r.notna().sum() >= hafta * 0.6 else None


def bicak_holdout(tarihler, idx, K: dict, ev100: dict, toplam) -> dict:
    pos = {t: i for i, t in enumerate(idx)}
    satir = []
    for t in tarihler:
        df = K[t].loc[[k for k in ev100[t] if k in K[t].index]]
        b = df.index[df["bicak"]]
        d = df.index[~df["bicak"]]
        if len(b) < 3:
            continue
        r = {"tarih": t, "bicak": len(b)}
        for ad, h in (("12 ay", 52), ("6 ay", 26)):
            fb = [v for v in (ileri(toplam, pos[t], h, k) for k in b) if v is not None]
            fd = [v for v in (ileri(toplam, pos[t], h, k) for k in d) if v is not None]
            r[ad] = (np.mean(fb) - np.mean(fd)) if fb and fd else np.nan
        satir.append(r)
    t = pd.DataFrame(satir)
    if t.empty or t["12 ay"].notna().sum() < 8:
        return {"yeterli": False, "donem": int(t["12 ay"].notna().sum()) if not t.empty else 0, "tablo": t}
    f12, f6 = t["12 ay"].dropna(), t["6 ay"].dropna()
    return {"yeterli": True, "donem": len(f12), "ort12": float(f12.mean()), "pay12": float((f12 < 0).mean()),
            "ort6": float(f6.mean()), "tablo": t,
            "m1": bool(f12.mean() < 0), "m2": bool((f12 < 0).mean() >= tt.BICAK_TUTARLILIK), "m3": bool(f6.mean() < 0)}


def _y(v, isaret=True):
    return at._y(v, isaret)


def gecikme_ekle(ek: int) -> tuple[int, ...]:
    """Ön kayıt model_testi_gecikme: yayın gecikmesine ek gün ekler; kâr sürprizi yalnız 13 hafta adayıyla sınanır."""
    if ek:
        for c in tt.GECIKME:
            tt.GECIKME[c] += ek
        return (13,)
    return PEAD_TUT


def _faiz_fon_altin(bp, kural) -> tuple:
    """Politika faizi, katılım fonu ve haftalık gram altın (veri kopyasına girer)."""
    from src import adil_test as at_
    from src import katilim_fonu

    faiz = None
    try:
        f = bp.TCMB().history("policy", period="max")
        sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
        faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
        faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        faiz = faiz.sort_index()
    except Exception as e:
        print(f"[uyari] politika faizi: {e}", file=sys.stderr)
    fon_kod, fon = katilim_fonu.seri(kural.get("nakit_fon_kodu") or "otomatik", VERI_BAS)
    altin = None
    try:
        altin = at_._gunluk_haftalik(bp.FX("gram-altin").history(start=VERI_BAS)["Close"])
    except Exception as e:
        print(f"[uyari] gram altın: {e}", file=sys.stderr)
    return faiz, fon_kod, fon, altin



def olcumsuz_testi(a_sonuc, a_tar, a_secim, K, ev100, calis, tufe, rastgele, rng, ozet) -> int:
    """Ön kayıt olcumsuz_kar (14.12.2026): reel kâr değişimi hesaplanamayan hisse takip listesine girmez."""
    from src import dogruluk as dg
    from src import veri_kopyasi as vk

    satir = []
    if not dg.kayitli_mi("olcumsuz_kar"):
        satir.append("Ölçülemeyen kâr testi: ön kayıt yok, koşulmadı.")
    elif not a_sonuc:
        satir.append("Ölçülemeyen kâr testi: A için yetersiz veri, sonuç yok.")
    else:
        def k_al(t):
            return K[t].loc[[x for x in ev100[t] if x in K[t].index]]

        def sec(t, k):
            return sepet(k, K[t]["skor"], ESIK_CANLI, SEPET_CANLI, ev100[t][:LIKIT30])

        u_secim, n_cik, farkli = {}, {}, 0
        for t in a_tar:
            k = k_al(t)
            uy = uygun_liste(k, K[t]["skor"], ESIK_CANLI)
            cik = [x for x in uy.index if bool(k.at[x, "kar_olcumsuz"])]
            n_cik[t] = len(cik)
            u_secim[t] = sec(t, k.drop(index=cik))
            farkli += set(u_secim[t]) != set(a_secim[t])
        bas = a_tar[0]
        dilim = (("tüm", bas, BIT), ("seçim", bas, SECIM_BIT), ("sınav", SINAV_BAS, BIT))
        s_u = calis(u_secim)
        oa = {ad: at.olc(a_sonuc["seri"], tufe, b, e) for ad, b, e in dilim}
        ou = {ad: at.olc(s_u, tufe, b, e) for ad, b, e in dilim}
        cikan = [t for t in a_tar if n_cik[t]]
        satir.append(f"Ölçülemeyen kâr testi (ön kayıt olcumsuz_kar, {bas.date()}-2025, {len(a_tar)} karar): "
                     f"uygun listeden çıkarılan ort. {np.mean(list(n_cik.values())):.1f} hisse "
                     f"({len(cikan)} karar gününde en az 1), sepeti değişen karar {farkli}.")
        for ad, _, _ in dilim:
            satir.append(f"  {ad}: A yıllık {_y(oa[ad]['yillik'])}, U {_y(ou[ad]['yillik'])}; "
                         f"en büyük düşüş A {_y(oa[ad]['dusus'])}, U {_y(ou[ad]['dusus'])}")
        if not farkli:
            satir.append("SONUÇ: ETKİSİZ (U hiçbir karar gününde farklı sepet kurmadı); kural değişmez.")
        else:
            def ge(a, b, pay=0.0):
                return a is not None and b is not None and a >= b - pay - 1e-12
            s1 = ge(ou["tüm"]["yillik"], oa["tüm"]["yillik"])
            s2 = ge(ou["sınav"]["yillik"], oa["sınav"]["yillik"])
            s3 = ge(ou["tüm"]["dusus"], oa["tüm"]["dusus"], 0.02)
            yr = []
            for _ in range(at.RASTGELE_ADET):
                sc = {}
                for t in a_tar:
                    k = k_al(t)
                    uy = uygun_liste(k, K[t]["skor"], ESIK_CANLI)
                    cik = list(rng.choice(list(uy.index), size=min(n_cik[t], len(uy)), replace=False)) if n_cik[t] else []
                    sc[t] = sec(t, k.drop(index=cik))
                y = at.olc(calis(sc), tufe, bas, BIT)["yillik"]
                if y is not None:
                    yr.append(y)
            yzd = float((np.array(yr) < ou["tüm"]["yillik"]).mean()) if yr and ou["tüm"]["yillik"] is not None else None
            bec = at.beceri(s_u, rastgele(u_secim, {t: ev100[t] for t in a_tar}), bas, BIT, esik=BECERI_A)
            if not (s1 and s2 and s3):
                sonuc = "ELENDİ (şart tutmadı)"
            elif yzd is not None and yzd >= 0.95:
                sonuc = "CANLIYA ADAY"
            elif yzd is not None and yzd >= 0.90:
                sonuc = "İZLEMEDE"
            else:
                sonuc = "ELENDİ"
            satir.append(f"  Şartlar: (1) tüm dönem getiri A'dan düşük değil {'evet' if s1 else 'hayır'}; "
                         f"(2) sınav {'evet' if s2 else 'hayır'}; (3) düşüş en çok 2 puan kötü {'evet' if s3 else 'hayır'}")
            satir.append(f"  Rastgele çıkarma yüzdeliği {_y(yzd, False) if yzd is not None else '–'} ({len(yr)} çekiliş); "
                         f"bilgi: olağan rastgele sepet yüzdeliği U {_y(bec['yuzdelik'], False) if bec else '–'}, "
                         f"A {_y(a_sonuc['bec']['yuzdelik'], False) if a_sonuc.get('bec') else '–'}")
            satir.append(f"SONUÇ: {sonuc}. Varyant denenmez.")
    satir += [ozet[0] if ozet else "", vk.satir(), "Yatırım tavsiyesi değildir."]
    (KOK / "raporlar").mkdir(exist_ok=True)
    (KOK / "raporlar" / f"olcumsuz_kar_ozet_{date.today().isoformat()}.txt").write_text("\n".join(satir) + "\n",
                                                                                      encoding="utf-8")
    print("\n".join(satir))
    return 0


def main() -> int:
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import dogruluk as dg
    from src import katilim_fonu, tms29, vergi
    from src import sinyal_testi as st
    from src import toplam_getiri as tg
    from src.evren import sektor_haritasi
    from src.teknik_filtreler import spekulatif

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] model_testi için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)
    kurallar = ts.kurallari_oku()
    kural = kurallar["geri_test"]
    from src import veri_kopyasi as vk

    def _fiyat_indir():
        ev = [c["symbol"] for c in bp.Index(kural.get("evren_endeks", "XUTUM")).components]
        f, e, enf, kat, bil = tg.uzun_veri_toplam(ev, VERI_BAS)
        return {"evren": ev, "fiyatlar": f, "endeks": e, "enflasyon": enf, "katki": kat, "bilgi": bil,
                "cikislar": dict(st.CIKISLAR)}

    paket, _ = vk.al("model_fiyat", _fiyat_indir)
    evren_tum, bilgi = paket["evren"], paket["bilgi"]
    fiyatlar, endeks_tam, enflasyon, katki_tam = paket["fiyatlar"], paket["endeks"], paket["enflasyon"], paket["katki"]
    st.CIKISLAR.update(paket["cikislar"])
    fiyatlar = {k: v for k, v in fiyatlar.items() if len(v)}
    idx_tam = endeks_tam.index
    kapanis_tam = pd.DataFrame({k: v["Close"] for k, v in fiyatlar.items()}).reindex(idx_tam)
    tutar_tam = pd.DataFrame({k: v["Close"] * v["Volume"] for k, v in fiyatlar.items() if "Volume" in v}).reindex(
        index=idx_tam, columns=kapanis_tam.columns)
    tutar_ort_tam = tutar_tam.rolling(26, min_periods=13).mean()
    katki_tam = katki_tam.reindex(index=idx_tam, columns=kapanis_tam.columns).fillna(0.0)
    verim_tam = katki_tam.rolling(52, min_periods=1).sum()
    fo = fiyat_olculeri(kapanis_tam, endeks_tam)
    spek_fiyat = spekulatif(kapanis_tam).fillna(False)

    idx = idx_tam[idx_tam <= BIT]
    endeks = endeks_tam.loc[idx]
    kapanis = kapanis_tam.loc[idx]
    getiri = kapanis.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).clip(-0.6, 1.5)
    katki = katki_tam.loc[idx]
    toplam = tg.toplam_getiri(getiri, katki)
    tufe = enflasyon.reindex(idx, method="ffill")
    tutar_ort = tutar_ort_tam.loc[idx]

    def _diger_indir():
        return _faiz_fon_altin(bp, kural)

    faiz, fon_kod, fon, altin_g = vk.al("model_diger", _diger_indir)[0]
    fon_r = at.nakit_getirisi(idx, faiz, at._gunluk_haftalik(fon) if fon is not None else None, vergi.fon_orani())
    altin = altin_g.reindex(idx, method="ffill") if altin_g is not None else None
    R = at.tutma_getirisi(toplam, dict(st.CIKISLAR), fon_r)
    w_end = pd.DataFrame(0.0, index=idx, columns=kapanis.columns)
    for t in idx:
        ev = at.likit_evren(tutar_ort, kapanis, t, LIKIT)
        if ev:
            v = tutar_ort.loc[t, ev]
            w_end.loc[t, ev] = (v / v.sum()).values
    bist_tr = tg.endeks_toplam(endeks, katki, w_end.shift(1))
    fon_seri = (1 + fon_r).cumprod()
    vg = pd.DataFrame({"hisse": bist_tr.pct_change(fill_method=None), "fon": fon_r,
                       **({"altin": altin.pct_change(fill_method=None)} if altin is not None else {})}, index=idx)
    karisim_hedef = at.KARISIM if altin is not None else {"hisse": 0.75, "fon": 0.25}
    ilk = idx[idx.searchsorted(SECIM_BAS - pd.Timedelta(days=7))]
    karisim = at.varlik_dagilimi(vg, {t: karisim_hedef for t in [ilk] + at.dengeleme_tarihleri(idx, SECIM_BAS, BIT, aylar=(1,))})

    def kiyas(bas, bit):
        return (at.olc(bist_tr, tufe, bas, bit), at.olc(karisim, tufe, bas, bit), at.olc(fon_seri, tufe, bas, bit))

    # Karar tarihleri, evrenler, mali veri, piyasa değeri, sektör
    tarihler = ag.karar_tarihleri(idx, SECIM_BAS, BIT)
    ev100 = {t: at.likit_evren(tutar_ort, kapanis, t, LIKIT) for t in tarihler}
    ev250 = {t: at.likit_evren(tutar_ort, kapanis, t, GENIS) for t in tarihler}
    gerekli = sorted({k for ev in ev250.values() for k in ev})
    son = tt.aciklanmis_son_ceyrek(date.today())
    ceyrekler, (y, c) = [], MALI_BAS
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)

    def mali_al(k):
        try:
            return k, tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} mali veri: {type(e).__name__}", file=sys.stderr)
            return k, {}

    def pd_al(k):
        try:
            return k, bp.Ticker(k).info.get("marketCap")
        except Exception:
            return k, None

    def _mali_indir():
        with ThreadPoolExecutor(max_workers=6) as h:
            m = dict(h.map(mali_al, gerekli))
            p = {k: v for k, v in h.map(pd_al, gerekli) if v}
        try:
            hr = sektor_haritasi()
        except Exception as e:
            print(f"[uyari] sektör haritası: {e}", file=sys.stderr)
            hr = {}
        return m, p, hr

    mali, pay, harita = vk.al("model_mali", _mali_indir)[0]

    K, kapsam, elenen = {}, {}, {}
    for t in tarihler:
        df = kesit_skor(t, ev250[t], mali, pay, kapanis_tam, fo, verim_tam, harita, kurallar)
        df["sektor"] = [harita.get(k) for k in df.index]
        K[t] = df
        e = [k for k in ev100[t] if k in df.index]
        # Kapsam = verisi yetecek hisseler: skoru hesaplanan + ön filtrede elenen (canlıda da elenir, eksik veri değil).
        # 12.12.2026 düzeltmesi (on_kayit model_testi_duzeltme): ilk koşu elenenleri eksik veri saymıştı.
        kapsam[t] = float(1.0 - df.loc[e, "veri_yok"].mean()) if e else 0.0
        elenen[t] = float((df.loc[e, "skor"].isna() & ~df.loc[e, "veri_yok"]).mean()) if e else 0.0
    yeterli = [t for t in tarihler if kapsam[t] >= KAPSAM_ESIK]
    print(f"[bilgi] skor kapsamı >= %70 olan ilk karar günü: {yeterli[0].date() if yeterli else 'yok'}", file=sys.stderr)
    rng = np.random.default_rng(at.TOHUM)

    def calis(secim):
        return at.portfoy(R, secim, fon_r)

    def rastgele(kalip, evrenler, n=at.RASTGELE_ADET):
        return [calis(at.rastgele_secimler(evrenler, kalip, rng)) for _ in range(n)]

    gecikme_ek = int(os.environ.get("GECIKME_EK") or 0)
    pead_tut = gecikme_ekle(gecikme_ek)
    rapor, ozet = [], []
    if gecikme_ek:
        ozet.append(f"GECİKME KONTROLÜ: yayın gecikmesi +{gecikme_ek} gün (çeyrek {tt.GECIKME[1]}, yıl sonu {tt.GECIKME[4]} gün); karar yalnız P satırından")
    # ---------------- A: canlı skor, canlı zincir
    a_tar = [t for t in yeterli if t >= A_BAS]
    a_secim = {t: sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], ESIK_CANLI, SEPET_CANLI,
                        ev100[t][:LIKIT30]) for t in a_tar}
    a_sonuc = None
    if len(a_tar) >= 8:
        a_bas = a_tar[0]
        s_a = calis(a_secim)
        o = at.olc(s_a, tufe, a_bas, BIT)
        alt_tanim = ((a_bas, SECIM_BIT), (SINAV_BAS, BIT))
        alt = [(at.olc(s_a, tufe, a, b), at.olc(bist_tr, tufe, a, b)) for a, b in alt_tanim]
        kb, kk, kf = kiyas(a_bas, BIT)
        hk = at.hedef_karari(o, kb, kk, kf, alt)
        bec = at.beceri(s_a, rastgele(a_secim, {t: ev100[t] for t in a_tar}), a_bas, BIT, esik=BECERI_A)
        sonuc = at.karar(hk[0], bec)
        dolu = np.mean([len(v) for v in a_secim.values()])
        a_sonuc = {"seri": s_a, "o": o, "sonuc": sonuc, "bec": bec}
        ozet.append(f"A canlı skor ({a_bas.date()}-2025, {len(a_tar)} karar, ort. {dolu:.1f} hisse): {sonuc}; yıllık "
                    f"{_y(o['yillik'])}, BIST 100 TG {_y(kb['yillik'])}, rastgele yüzdelik {_y(bec['yuzdelik'], False) if bec else '–'}")
        rapor.append(at.bolum("A. Canlı skor ve canlı zincir", "Skor >= 3,5, bıçak ve spekülatif hariç, 6 en likit 30 + 4 diğer, "
                              "boş yer fonda; yılda dört karar.", a_bas, BIT, {"A": o, "BIST 100 TG": kb, "Karışım": kk,
                              "Katılım fonu": kf}, hk, bec, ""))
    else:
        ozet.append(f"A canlı skor: yetersiz veri ({len(a_tar)} karar günü skor kapsamı %70'in üstünde)")
    if os.environ.get("SADECE") == "ONFILTRE":
        from src import on_filtre_testi
        return on_filtre_testi.calistir({
            "a_tar": a_tar, "ev100": ev100, "kapanis_tam": kapanis_tam, "tutar_ort_tam": tutar_ort_tam,
            "enflasyon": enflasyon, "tufe": tufe, "mali": mali, "pay": pay, "harita": harita, "fo": fo,
            "verim_tam": verim_tam, "kurallar": kurallar, "Rg": R, "fon_r": fon_r, "mali_al": mali_al,
            "pd_al": pd_al, "kesit_skor": kesit_skor, "rng": rng, "ozet": ozet, "SINAV_BAS": SINAV_BAS,
            "BIT": BIT, "LIKIT30": LIKIT30})
    if os.environ.get("SADECE") == "OLCUMSUZ":
        return olcumsuz_testi(a_sonuc, a_tar, a_secim, K, ev100, calis, tufe, rastgele, rng, ozet)
    if os.environ.get("SADECE") == "A":
        # Veri kopyası kontrolü: yalnız canlı kural A (ön kayıt veri_kopyasi).
        if a_sonuc:
            ozet.append("A alt dönemler: " + ", ".join(f"{a.date()}–{b_.date()} {_y(at.olc(a_sonuc['seri'], tufe, a, b_)['yillik'])}"
                                                       for a, b_ in ((a_tar[0], SECIM_BIT), (SINAV_BAS, BIT))))
        ozet.append(f"Veri: {len(fiyatlar)} hisse fiyatı, borsadan çıkan {len(st.CIKISLAR)} pay (bülten, 2015 sonundan), "
                    f"mali tablo İş Yatırım {MALI_BAS[0]}Q{MALI_BAS[1]}'den, yayın gecikmesi {tt.GECIKME[1]}/{tt.GECIKME[4]} gün.")
        ozet.append(vk.satir())
        ozet.append("Yatırım tavsiyesi değildir.")
        (KOK / "raporlar").mkdir(exist_ok=True)
        ek = os.environ.get("KOSU_ADI") or "1"
        (KOK / "raporlar" / f"veri_kopyasi_A{ek}_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n",
                                                                                              encoding="utf-8")
        print("\n".join(ozet))
        return 0

    # ---------------- B: düşen bıçak, 2020 öncesi
    b_tar = [t for t in tarihler if t <= BICAK_BIT]
    b = bicak_holdout(b_tar, idx, K, ev100, toplam)
    if b["yeterli"]:
        a4 = [t for t in yeterli if t <= BICAK_BIT]
        m4 = None
        if len(a4) >= 8:
            sb = {t: sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], ESIK_CANLI, SEPET_CANLI,
                           ev100[t][:LIKIT30], bicak_haric=False) for t in a4}
            y_h = at.yillik(calis({t: a_secim.get(t) or sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"],
                                  ESIK_CANLI, SEPET_CANLI, ev100[t][:LIKIT30]) for t in a4}), a4[0], BICAK_BIT)
            y_d = at.yillik(calis(sb), a4[0], BICAK_BIT)
            m4 = y_h is not None and y_d is not None and y_h >= y_d - 1e-12
        gecti = b["m1"] and b["m2"] and b["m3"] and m4 is not False
        ozet.append(f"B düşen bıçak 2020 öncesi ({b['donem']} dönem): {'GEÇTİ' if gecti else 'geçmedi'}; 12 ayda fark "
                    f"{_y(b['ort12'])}, geride kaldığı dönem %{b['pay12']*100:.0f}, 6 ayda {_y(b['ort6'])}, "
                    f"bıçaksız sepet {'iyi' if m4 else ('kötü' if m4 is False else 'ölçülemedi')}")
    else:
        ozet.append(f"B düşen bıçak 2020 öncesi: yetersiz veri ({b['donem']} dönem, en az 8 gerek)")

    # ---------------- C ve D: seçim ve sınav
    s_tar = [t for t in yeterli if t >= SECIM_BAS]
    secim_ok = bool(s_tar) and (SECIM_BIT - s_tar[0]).days >= SECIM_MIN_YIL * 365 - 30
    a_sinav = at.yillik(a_sonuc["seri"], SINAV_BAS, BIT) if a_sonuc else None
    kb_s, kk_s, kf_s = kiyas(SINAV_BAS, BIT)

    def sinav(ad, secim, evrenler, rand_fn=None):
        s = calis(secim)
        o = at.olc(s, tufe, SINAV_BAS, BIT)
        hk = at.hedef_karari(o, kb_s, kk_s, kf_s, None)
        rs = rand_fn() if rand_fn else rastgele({t: v for t, v in secim.items()}, evrenler)
        bec = at.beceri(s, rs, SINAV_BAS, BIT, esik=BECERI_CD)
        ustun = o["yillik"] is not None and a_sinav is not None and o["yillik"] > a_sinav
        gecti = hk[0] and bec is not None and bec["gecti"] and ustun
        return {"ad": ad, "o": o, "bec": bec, "hk": hk, "ustun": ustun, "gecti": gecti}

    c_tab, d_tab, c_kaz, d_kaz = [], [], None, None
    if secim_ok:
        t0 = s_tar[0]
        for wad, w in AGIRLIKLAR.items():
            for esik in ESIKLER:
                for n, kalip in SEPETLER.items():
                    sec = {t: sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], ayar_skoru(K[t], w), esik, kalip,
                                    ev100[t][:LIKIT30]) for t in s_tar}
                    y_s = at.yillik(calis(sec), t0, SECIM_BIT)
                    c_tab.append({"aday": f"{wad}, eşik {esik}, {n} hisse", "secim": sec, "y": y_s})
        # G: 5 ve 10 hisse, sektör sınırı ve adil değerde çıkış (ön kayıt model_testi_adil_cikis)
        for n in (5, 10):
            g_ad = [(2, None, "sektör sınırlı, çıkışsız")] + [(sn, md, f"{'sektör sınırlı' if sn else 'sınırsız'}, adil değerde sat, "
                                                              + ("yerine sıradaki" if md == "yeni" else "parayı fona"))
                                                             for sn in (None, 2) for md in ("yeni", "fon")]
            for sn, md, ad in g_ad:
                if md is None:
                    sec = {t: sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], ESIK_CANLI, SEPETLER[n],
                                    ev100[t][:LIKIT30], sinir=sn) for t in s_tar}
                else:
                    sec = adil_cikisli(s_tar, idx, K, ev100, kapanis, SEPETLER[n], sn, md)
                c_tab.append({"aday": f"canlı skor, {n} hisse, {ad}", "secim": sec, "y": at.yillik(calis(sec), t0, SECIM_BIT),
                              "tur": "G" if md else "C"})
        c_tab.sort(key=lambda r: -(r["y"] if r["y"] is not None else -9))
        ck0 = c_tab[0]
        ev_c = {t: ev100[t] for t in s_tar}
        c_kaz = sinav(ck0["aday"], ck0["secim"], ev_c,
                      (lambda: [calis(rastgele_yogun(ck0["secim"], s_tar, ev_c, rng)) for _ in range(at.RASTGELE_ADET)])
                      if ck0.get("tur") == "G" else None)
        ref = {n: at.yillik(calis({t: sepet(K[t].loc[[k for k in ev100[t] if k in K[t].index]], K[t]["skor"], ESIK_CANLI,
                                             SEPETLER[n], ev100[t][:LIKIT30]) for t in s_tar}), t0, SECIM_BIT) for n in (5, 10)}
        g_satir = (f"G seçim dönemi yıllık (kıyas: canlı skor sınırsız çıkışsız 5 hisse {_y(ref[5])}, 10 hisse {_y(ref[10])}): "
                   + "; ".join(f"{r['aday'].replace('canlı skor, ', '')} {_y(r['y'])}" for r in c_tab
                               if r["aday"].startswith("canlı skor")))
        # D: sektör rotasyonu
        g26 = fo["getiri26"]
        kontrol = sorted({idx[i] for i in range(len(idx)) if idx[i] >= t0})
        sekt = {t: sektor_puani(t, at.likit_evren(tutar_ort, kapanis, t, GENIS), g26, harita) for t in kontrol}
        sekt.update({t: sektor_puani(t, ev250[t], g26, harita) for t in s_tar})
        ev_d = {t: [k for k in ev250[t] if not bool(spek_fiyat.at[t, k])] for t in s_tar}
        for k_s in SEKTOR_K:
            for n_h in SEKTOR_N:
                for ck in ("E1", "E2"):
                    sec = rotasyon(s_tar, idx, K, sekt, toplam, tufe, bist_tr, k_s, n_h, ck)
                    y_s = at.yillik(calis(sec), t0, SECIM_BIT)
                    d_tab.append({"aday": f"{k_s} sektör x {n_h} hisse, {'hedefte sat' if ck == 'E1' else 'sektör ilk 3ten düşünce sat'}",
                                  "secim": sec, "y": y_s, "tur": "D"})
        # F: yoğun rotasyon (ön kayıt model_testi_yogun), D ile tek aile
        t13 = tutar_tam.rolling(13, min_periods=8).mean().reindex(idx)
        t52 = tutar_tam.rolling(52, min_periods=26).mean().reindex(idx)
        akis = {t: akis_puani(t, at.likit_evren(tutar_ort, kapanis, t, GENIS), t13, t52, harita) for t in kontrol}
        siralar = {"GG": sekt, "AK": akis}
        sira_ad = {"GG": "göreli güç", "AK": "para akışı"}
        for k_s in YOGUN_K:
            for sa in YOGUN_SIRA:
                sec = yogun_rotasyon(s_tar, idx, K, siralar[sa], toplam, tufe, bist_tr, k_s)
                d_tab.append({"aday": f"yoğun {k_s} hisse, {sira_ad[sa]}, hedefte sat ve sıradakine geç",
                              "secim": sec, "y": at.yillik(calis(sec), t0, SECIM_BIT), "tur": "F", "sira": sa, "k": k_s})
        d_tab.sort(key=lambda r: -(r["y"] if r["y"] is not None else -9))
        dk = d_tab[0]
        rfn = rastgele_yogun if dk["tur"] == "F" else rastgele_rotasyon
        d_kaz = sinav(dk["aday"], dk["secim"], ev_d,
                      lambda: [calis(rfn(dk["secim"], s_tar, ev_d, rng)) for _ in range(at.RASTGELE_ADET)])
        fk = next(r for r in d_tab if r["tur"] == "F")
        f_seri = calis(fk["secim"])
        on = calis(yogun_rotasyon(s_tar, idx, K, siralar[fk["sira"]], toplam, tufe, bist_tr, 10))
        dus_s, oyn_s = risk(f_seri, t0, SECIM_BIT)
        dus_t, oyn_t = risk(f_seri, SINAV_BAS, BIT)
        a_dus, a_oyn = risk(a_sonuc["seri"], SINAV_BAS, BIT) if a_sonuc else (None, None)
        yogun_satir = (f"F yoğun: en iyi '{fk['aday']}' seçim {_y(fk['y'])}, sınav {_y(at.yillik(f_seri, SINAV_BAS, BIT))}/yıl "
                       f"(10 hisseli hali {_y(at.yillik(on, t0, SECIM_BIT))} / {_y(at.yillik(on, SINAV_BAS, BIT))}, canlı sepet "
                       f"{_y(a_sinav)}); en büyük düşüş seçim {_y(dus_s)}, sınav {_y(dus_t)} (canlı {_y(a_dus)}); "
                       f"oynaklık {_y(oyn_s, False)} / {_y(oyn_t, False)} (canlı {_y(a_oyn, False)})")
        for harf, kz, tab in (("C ayarlar", c_kaz, c_tab), ("D+F sektör rotasyonu (12 aday)", d_kaz, d_tab)):
            ozet.append(f"{harf}: seçilen '{kz['ad']}' (seçim dönemi {_y(tab[0]['y'])}); sınav 2021-25 {'GEÇTİ' if kz['gecti'] else 'geçmedi'}: "
                        f"yıllık {_y(kz['o']['yillik'])} vs canlı kural {_y(a_sinav)}, rastgele yüzdelik "
                        f"{_y(kz['bec']['yuzdelik'], False) if kz['bec'] else '–'} (eşik %99), hedef {'evet' if kz['hk'][0] else 'hayır'}")
        ozet.append(yogun_satir)
        ozet.append(g_satir)
        ozet.append(f"Aday sayısı: C+G {len(c_tab)}, D+F {len(d_tab)}, toplam {len(c_tab) + len(d_tab)}; eşik %99 değişmedi "
                    "(çok aday şansla geçme ihtimalini artırır).")
    else:
        ozet.append(f"C ve D: seçim yapılamadı (skor kapsamı %70'i 2010-07 ile 2017 arasında geçmedi; ilk: "
                    f"{s_tar[0].date() if s_tar else 'yok'})")

    # ---------------- H, P (ön kayıt model_testi_ek) ve V, B (dagilim_ek)
    olcu_tab = []

    def olcu_satiri(ad, seri, bas_s):
        s_o = at.olc(seri, tufe, SINAV_BAS, BIT)
        olcu_tab.append({"Aday": ad, "Seçim yıllık": _y(at.yillik(seri, bas_s, SECIM_BIT)), "Sınav yıllık": _y(s_o["yillik"]),
                         "Sınav 12 ayda reel %10+": _y(s_o["acik_fark"], False), "Sınav en büyük düşüş": _y(s_o["dusus"])})

    def aile_satiri(harf, kz, tab_y):
        return (f"{harf}: seçilen '{kz['ad']}' (seçim dönemi {_y(tab_y)}); sınav 2021-25 {'GEÇTİ' if kz['gecti'] else 'geçmedi'}: "
                f"yıllık {_y(kz['o']['yillik'])} vs canlı kural {_y(a_sinav)}, rastgele yüzdelik "
                f"{_y(kz['bec']['yuzdelik'], False) if kz['bec'] else '–'} (eşik %99), hedef {'evet' if kz['hk'][0] else 'hayır'}; "
                f"12 ayda reel %10+ {_y(kz['o']['acik_fark'], False)}, en büyük düşüş {_y(kz['o']['dusus'])}")

    ek_aday = 0
    if a_sonuc:
        olcu_satiri("A canlı sepet", a_sonuc["seri"], a_sonuc["seri"].dropna().index[0])
    if secim_ok:
        t0 = s_tar[0]
        for r in c_tab + d_tab:
            olcu_satiri(r["aday"], calis(r["secim"]), t0)
        h_tab = []
        for x in CEKIRDEK_X:
            sec, cek, uydu = cekirdek_uydu(s_tar, K, ev100, tutar_ort, x)
            h_tab.append({"aday": f"çekirdek-uydu %{x*100:.0f}/%{100-x*100:.0f}", "secim": sec, "cek": cek, "uydu": uydu,
                          "x": x, "y": at.yillik(calis(sec), t0, SECIM_BIT)})
            olcu_satiri(h_tab[-1]["aday"], calis(sec), t0)
        h_tab.sort(key=lambda r: -(r["y"] if r["y"] is not None else -9))
        hk0 = h_tab[0]
        ev_h = {t: ev100[t] for t in s_tar}
        pay_u = (1 - hk0["x"]) / sum(UYDU_KALIP)

        def h_rastgele():
            out = []
            for _ in range(at.RASTGELE_ADET):
                ru = at.rastgele_secimler(ev_h, hk0["uydu"], rng)
                out.append(calis({t: birlestir(hk0["cek"][t], list(ru.get(t) or []), pay_u) for t in s_tar}))
            return out
        h_kaz = sinav(hk0["aday"], hk0["secim"], ev_h, h_rastgele)
        ozet.append(aile_satiri("H çekirdek-uydu (2 aday)", h_kaz, hk0["y"]))
        ek_aday += len(h_tab)
        lv = {}
        for t in s_tar:
            kd = K[t].loc[[k for k in ev100[t] if k in K[t].index]]
            lv[t] = dusuk_oynaklik(t, ev100[t], fo["oynaklik"], kd)

        def l2(t):
            kd = K[t].loc[[k for k in ev100[t] if k in K[t].index]]
            sk = (1 - L_AGIRLIK) * pd.to_numeric(kd["skor"], errors="coerce") + L_AGIRLIK * lv[t][1].reindex(kd.index).fillna(3.0)
            return sepet(kd, sk, ESIK_CANLI, SEPET_CANLI, ev100[t][:LIKIT30])
        l_tab = []
        for ad, sec in (("L1 düşük oynaklık %30", {t: lv[t][0] for t in s_tar}),
                        ("L2 canlı skor + düşük oynaklık bileşeni", {t: l2(t) for t in s_tar})):
            ser = calis(sec)
            l_tab.append({"aday": ad, "secim": sec, "y": at.yillik(ser, t0, SECIM_BIT)})
            olcu_satiri(ad, ser, t0)
        l_tab.sort(key=lambda r: -(r["y"] if r["y"] is not None else -9))
        l_kaz = sinav(l_tab[0]["aday"], l_tab[0]["secim"], ev_h)
        ozet.append(aile_satiri("L düşük oynaklık (2 aday)", l_kaz, l_tab[0]["y"]))
        ek_aday += len(l_tab)

    p_tar = pead_tarihleri(idx, SECIM_BAS, BIT)
    if len(p_tar) >= 8:
        ev_p = {t: [k for k in at.likit_evren(tutar_ort, kapanis, t, LIKIT) if not bool(spek_fiyat.at[t, k])] for t in p_tar}
        p0 = p_tar[0]
        p_tab = []
        for tut in pead_tut:
            sec = pead_secim(p_tar, idx, ev_p, mali, tut)
            p_tab.append({"aday": f"kâr sürprizi, {tut} hafta tut", "secim": sec, "y": at.yillik(calis(sec), p0, SECIM_BIT)})
            olcu_satiri(p_tab[-1]["aday"], calis(sec), p0)
        p_tab.sort(key=lambda r: -(r["y"] if r["y"] is not None else -9))
        pk0 = p_tab[0]
        ev_pr = {t: ev_p.get(t) or ev_p[max(x for x in p_tar if x <= t)] for t in pk0["secim"]}
        p_kaz = sinav(pk0["aday"], pk0["secim"], ev_pr)
        dolu = np.mean([len(v) for t, v in pk0["secim"].items() if t in ev_p])
        ozet.append(aile_satiri(f"P kâr sürprizi ({len(p_tab)} aday, {len(p_tar)} açıklama dönemi, ort. {dolu:.1f} hisse)", p_kaz, pk0["y"]))
        ek_aday += len(p_tab)
        ev_q = {t: [k for k in ev_p[t] if not ts.finans_grubu_mu(harita.get(k))] for t in p_tar}
        q_sec = q_secim(p_tar, idx, ev_q, mali, K, tarihler)
        ev_qr = {t: ev_q.get(t) or ev_q[max(x for x in p_tar if x <= t)] for t in q_sec}
        q_ser = calis(q_sec)
        olcu_satiri("istikrarlı kâr + düşen borç, 5 hisse", q_ser, p0)
        q_kaz = sinav("istikrarlı kâr + düşen borç, 5 hisse, 13 hafta", q_sec, ev_qr)
        dolu_q = np.mean([len(v) for t, v in q_sec.items() if t in ev_q])
        ozet.append(aile_satiri(f"Q istikrarlı kâr + düşen borç (1 aday, finansallar hariç, ort. {dolu_q:.1f} hisse)", q_kaz,
                                at.yillik(q_ser, p0, SECIM_BIT)))
        ek_aday += 1
    else:
        ozet.append(f"P kâr sürprizi: yetersiz veri ({len(p_tar)} açıklama dönemi)")

    if "altin" in vg:
        from src.birlesik_test import DAGILIM, reel_faiz, rejim
        try:
            t_ay = bp.Inflation().tufe(start=VERI_BAS)
            t_ay.index = pd.to_datetime(t_ay.index).tz_localize(None)
            reel = reel_faiz(faiz, pd.to_numeric(t_ay.sort_index()["YearlyInflation"], errors="coerce") / 100, idx)
        except Exception as e:
            print(f"[uyari] reel faiz: {e}", file=sys.stderr)
            reel = pd.Series(np.nan, index=idx)
        vgd = vg[["hisse", "altin", "fon"]]
        taban = {t: DAGILIM[rejim(reel.get(t))] for t in at.dengeleme_tarihleri(idx, SECIM_BAS, BIT)}
        carpan = oynaklik_carpani(vgd["hisse"])
        fk_ort = pd.Series({t: K[t].loc[[k for k in ev100[t] if k in K[t].index], "fk"].where(lambda s: s > 0).median()
                            for t in tarihler if "fk" in K[t]})
        kademe, acilma, sinyal = boga_kademesi(idx, reel, fk_ort, tarihler)

        def dag(kw):
            return at.varlik_dagilimi(vgd, dag_hedefleri(idx, taban, **kw))
        s_taban = dag({})
        olcu_satiri("dağılım tabanı (canlı kural)", s_taban, SECIM_BAS)
        kb_d, kk_d, kf_d = kiyas(SINAV_BAS, BIT)
        for ad, kw, ser in (("V1 oynaklığa göre hisse payı", "carpan", carpan), ("B1 erken boğa (faiz yönü + ucuz F/K)", "kademe", kademe)):
            s = dag({kw: ser})
            olcu_satiri(ad, s, SECIM_BAS)
            ys, yt = at.yillik(s, SECIM_BAS, SECIM_BIT), at.yillik(s, SINAV_BAS, BIT)
            bs_, bt_ = at.yillik(s_taban, SECIM_BAS, SECIM_BIT), at.yillik(s_taban, SINAV_BAS, BIT)
            o = at.olc(s, tufe, SINAV_BAS, BIT)
            hk = at.hedef_karari(o, kb_d, kk_d, kf_d, None)
            n = len(ser)
            yr = [at.yillik(dag({kw: kaydir_seri(ser, int(k))}), SINAV_BAS, BIT)
                  for k in rng.integers(DAG_MIN_KAYMA, n - DAG_MIN_KAYMA, at.RASTGELE_ADET)]
            yr = np.array([v for v in yr if v is not None])
            yzd = float((yr < yt).mean()) if len(yr) and yt is not None else None
            kos = [ys is not None and bs_ is not None and ys > bs_, yt is not None and bt_ is not None and yt > bt_,
                   yzd is not None and yzd >= BECERI_CD, hk[0]]
            dus_s, dus_t = at.olc(s, tufe, SECIM_BAS, SECIM_BIT)["dusus"], o["dusus"]
            tb_s, tb_t = at.olc(s_taban, tufe, SECIM_BAS, SECIM_BIT), at.olc(s_taban, tufe, SINAV_BAS, BIT)
            ek = f"; sinyal {acilma} kez açıldı, geçse de yalnız 'izlemede'" if kw == "kademe" else ""
            ozet.append(f"{ad}: {'GEÇTİ' if all(kos) else 'geçmedi'} ({'/'.join('✓' if k else '✗' for k in kos)}); seçim "
                        f"{_y(ys)} vs taban {_y(bs_)}, sınav {_y(yt)} vs {_y(bt_)}, rastgele {_y(yzd, False)}; en büyük düşüş "
                        f"seçim {_y(dus_s)} (taban {_y(tb_s['dusus'])}), sınav {_y(dus_t)} ({_y(tb_t['dusus'])}); 12 ayda reel %10+ "
                        f"sınav {_y(o['acik_fark'], False)} (taban {_y(tb_t['acik_fark'], False)}){ek}")
            ek_aday += 1
        r_tam, r_tar = esikli_simule(vgd, taban, R_ESIK, SECIM_BAS, BIT)
        r_tab0, _ = esikli_simule(vgd, taban, None, SECIM_BAS, BIT)
        olcu_satiri("R eşikli dengeleme (5 puan)", r_tam, SECIM_BAS)
        olcu_satiri("R kıyası: takvimli dengeleme (aynı döngü)", r_tab0, SECIM_BAS)
        r_t, r_t_tar = esikli_simule(vgd, taban, R_ESIK, SINAV_BAS, BIT)
        r_t0, _ = esikli_simule(vgd, taban, None, SINAV_BAS, BIT)
        ys_r, ys_0 = at.yillik(r_tam, SECIM_BAS, SECIM_BIT), at.yillik(r_tab0, SECIM_BAS, SECIM_BIT)
        yt_r, yt_0 = at.yillik(r_t, SINAV_BAS, BIT), at.yillik(r_t0, SINAV_BAS, BIT)
        hft = r_t.index[1:]
        yr = []
        for _ in range(at.RASTGELE_ADET):
            z = set(hft[rng.choice(len(hft), size=min(len(r_t_tar), len(hft)), replace=False)])
            yr.append(at.yillik(esikli_simule(vgd, taban, None, SINAV_BAS, BIT, zorla=z)[0], SINAV_BAS, BIT))
        yr = np.array([v for v in yr if v is not None])
        yzd_r = float((yr < yt_r).mean()) if len(yr) and yt_r is not None else None
        o_r = at.olc(r_t, tufe, SINAV_BAS, BIT)
        hk_r = at.hedef_karari(o_r, kb_d, kk_d, kf_d, None)
        kos_r = [ys_r is not None and ys_0 is not None and ys_r > ys_0, yt_r is not None and yt_0 is not None and yt_r > yt_0,
                 yzd_r is not None and yzd_r >= BECERI_CD, hk_r[0]]
        n_s = sum(1 for t in r_tar if t <= SECIM_BIT)
        ozet.append(f"R eşikli dengeleme (5 puan): {'GEÇTİ' if all(kos_r) else 'geçmedi'} ({'/'.join('✓' if k else '✗' for k in kos_r)}); "
                    f"seçim {_y(ys_r)} vs takvimli {_y(ys_0)} ({n_s} dengeleme), sınav {_y(yt_r)} vs {_y(yt_0)} "
                    f"({len(r_t_tar)} dengeleme), rastgele {_y(yzd_r, False)}; sınav en büyük düşüş {_y(o_r['dusus'])}, "
                    f"12 ayda reel %10+ {_y(o_r['acik_fark'], False)}")
        ek_aday += 1
        ozet.append("B1'de CDS ve yabancı akışı koşulu veri olmadığı için atlandı (ücretsiz CDS geçmişi yok, EVDS anahtarı yok); "
                    "kural kalan iki koşulun ikisi birden olarak sınandı. Piyasa F/K'sı likit 100 ortancası (vekil).")
    else:
        ozet.append("V1 ve B1: gram altın verisi alınamadı, sınanamadı")
    if secim_ok:
        ozet.append(f"Yeni adaylar: {ek_aday}; tüm testte toplam {len(c_tab) + len(d_tab) + ek_aday} aday, eşik %99 değişmedi.")

    # ---------------- veri ve banka kapsamı
    yil_kapsam = pd.Series(kapsam).groupby(lambda t: t.year).mean()
    finans = [k for k in (ev250[tarihler[-1]] if tarihler else []) if ts.finans_grubu_mu(harita.get(k))]
    yq, cq = tt.aciklanmis_son_ceyrek(BIT.date())
    sekiz = [tt.anahtar(*tt.onceki(yq, cq, i)) for i in range(8)]
    tam = [k for k in finans if all(q in (mali.get(k, {}).get("net") or {}) and q in (mali.get(k, {}).get("ozkaynak") or {})
                                    for q in sekiz)]
    banka_pay = len(tam) / len(finans) if finans else None
    ozet.append(f"Banka/sigorta verisi: likit 250'deki {len(finans)} finans hissesinin {len(tam)}'ünde son 8 çeyrek net kâr ve "
                f"özkaynak var ({_y(banka_pay, False) if banka_pay is not None else '–'}; eşik %80) -> "
                f"{'finanslar etiketlere girer' if banka_pay is not None and banka_pay >= 0.8 else 'etiketlerden ayırma önerilir'}")
    ozet.append("Veri kapsamı yıllara göre (ön filtrede elenen payı): " + ", ".join(
        f"{y} %{v*100:.0f} ({pd.Series(elenen).groupby(lambda t: t.year).mean().get(y, 0)*100:.0f})" for y, v in yil_kapsam.items()))
    ozet.append(f"Veri: {len(fiyatlar)} hisse fiyatı ({bilgi if isinstance(bilgi, str) else 'borsapy'}), mali tablo İş Yatırım "
                f"{MALI_BAS[0]}Q{MALI_BAS[1]}'den, fon {fon_kod or 'yok (politika faizi %85)'}; 2026 kullanılmadı.")
    ozet.append("Geçmişte olmayan gruplar (kurum, fon/yabancı, makro sektör) nötr 3 sayıldı; canlıdakinden 3'e yakın skor demek.")
    ozet.append("Yatırım tavsiyesi değildir.")

    tablo_c = at.tablo([{"Aday": r["aday"], "Seçim dönemi yıllık": _y(r["y"])} for r in c_tab[:10]]) if c_tab else "–"
    tablo_d = at.tablo([{"Aday": r["aday"], "Seçim dönemi yıllık": _y(r["y"])} for r in d_tab]) if d_tab else "–"
    bt = b.get("tablo")
    metin = (f"# Model doğrulama testi ({date.today().isoformat()})\n\nÖn kayıt: config/on_kayit.yaml, model_testi (12.12.2026).\n\n"
             "## Özet\n\n" + "\n".join(f"- {s}" for s in ozet) + "\n\n" + "\n\n".join(rapor)
             + "\n\n## C: seçim dönemi en iyi 10 aday\n\n" + tablo_c + "\n\n## D: sektör rotasyonu adayları\n\n" + tablo_d
             + "\n\n## Her aday: seçim/sınav getirisi, 12 ayda reel %10+ payı, en büyük düşüş (bilgi)\n\n"
             + (at.tablo(olcu_tab) if olcu_tab else "–")
             + "\n\n## B: bıçak dönemleri (bıçak eksi diğerleri, ileri getiri)\n\n"
             + (at.tablo([{"Tarih": str(r.tarih.date()), "Bıçak": r.bicak, "12 ay": _y(r["12 ay"]), "6 ay": _y(r["6 ay"])}
                          for _, r in bt.iterrows()]) if bt is not None and not bt.empty else "–")
             + "\n\n## Sınırlar\n\n- Puanlar likit 250 içinde sıralandı (canlıda tüm taranan BIST); sepet likit 100'den.\n"
             "- En likit 30, BIST 30 yerine kullanıldı. Borsadan çıkanlar 2015 sonundan beri evrende; öncesinde hayatta kalma yanlılığı var.\n"
             "- Sektörler bugünkü BIST sektör endekslerinden. Sektör rotasyonunda çıkış kontrolü 4 haftada bir; kalan hisseler eşit paya dengelenir.\n\n"
             "Bilgi amaçlıdır, yatırım tavsiyesi değildir.\n")
    (KOK / "raporlar").mkdir(exist_ok=True)
    ek_ad = f"_gecikme{gecikme_ek}" if gecikme_ek else ""
    (KOK / "raporlar" / f"model_testi{ek_ad}_{date.today().isoformat()}.md").write_text(metin, encoding="utf-8")
    (KOK / "raporlar" / f"model_testi{ek_ad}_ozet_{date.today().isoformat()}.txt").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print("\n".join(ozet))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
