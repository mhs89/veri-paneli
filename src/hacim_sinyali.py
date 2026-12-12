"""Piyasa hacmi giriş sinyali testi (ön kayıt: config/on_kayit.yaml, test: hacim_sinyali, 12.12.2026).

S1: BIST 100 kapanışı 200 günlük ortalamanın üstünde VE hacim 50 günlük ortalamanın üstünde -> endeks, değilse nakit.
S0: yalnız 200 günlük ortalama kuralı. B: al ve tut. 2015-2025, günlük.
Ölçüt: S1 yıllık getirisi rastgele zamanlamaların >= %95'inden ve S0'dan yüksek.
Çıktı: raporlar/hacim_sinyali_ozet_<tarih>.txt (kısa özet).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "hacim_sinyali"
BAS, BIT = pd.Timestamp("2015-01-01"), pd.Timestamp("2025-12-31")
ALT = [(pd.Timestamp("2015-01-01"), pd.Timestamp("2019-12-31")), (pd.Timestamp("2020-01-01"), BIT)]
MALIYET = 0.002          # her geçişte (tek yön)
DENEME = 500
ESIK = 0.95
FON_VEKIL_ORAN = 0.85
GUN = 252


def sinyaller(kapanis: pd.Series, hacim: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(S1, S0) boolean; t günü kapanışında bilinen veriyle."""
    ort200 = kapanis.rolling(200, min_periods=200).mean()
    hort50 = hacim.rolling(50, min_periods=50).mean()
    s0 = (kapanis > ort200) & ort200.notna()
    s1 = s0 & (hacim > hort50) & hort50.notna()
    return s1, s0


def pozisyon(sinyal: pd.Series) -> pd.Series:
    """t kapanışı sinyali, t+1 kapanışında işlem: t+2 günü getirisinden itibaren piyasada."""
    return sinyal.astype(float).shift(2).fillna(0.0)


def strateji_getirisi(poz: pd.Series, r_endeks: pd.Series, r_nakit: pd.Series, maliyet: float = MALIYET) -> pd.Series:
    gecis = poz.diff().abs().fillna(0.0)
    return poz * r_endeks + (1 - poz) * r_nakit - gecis * maliyet


def yillik(r: pd.Series) -> float:
    r = r.dropna()
    if len(r) == 0:
        return np.nan
    return float((1 + r).prod() ** (GUN / len(r)) - 1)


def en_buyuk_dusus(r: pd.Series) -> float:
    d = (1 + r.fillna(0)).cumprod()
    return float((d / d.cummax() - 1).min())


def bloklar(poz: np.ndarray) -> tuple[list[int], list[int], int]:
    """Ardışık piyasada (1) ve nakitte (0) kalma süreleri ve ilk durum."""
    poz = np.asarray(poz).astype(int)
    if len(poz) == 0:
        return [], [], 0
    sinir = np.flatnonzero(np.diff(poz)) + 1
    parcalar = np.split(poz, sinir)
    acik = [len(p) for p in parcalar if p[0] == 1]
    kapali = [len(p) for p in parcalar if p[0] == 0]
    return acik, kapali, int(poz[0])


def rastgele_zamanlama(poz: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Süre sıralarını karıştırır: piyasada kalma oranı ve geçiş sayısı aynı kalır."""
    acik, kapali, ilk = bloklar(poz)
    a = list(rng.permutation(acik)) if acik else []
    k = list(rng.permutation(kapali)) if kapali else []
    cikti, durum = [], ilk
    while a or k:
        kaynak = a if durum == 1 else k
        if kaynak:
            cikti.extend([durum] * int(kaynak.pop()))
        durum = 1 - durum
    return np.array(cikti, dtype=float)


def rastgele_yuzdelik(poz: pd.Series, r_endeks: pd.Series, r_nakit: pd.Series, deneme: int = DENEME,
                      tohum: int = 20261212) -> tuple[float, np.ndarray]:
    rng = np.random.default_rng(tohum)
    hedef = yillik(strateji_getirisi(poz, r_endeks, r_nakit))
    sonuc = np.empty(deneme)
    for i in range(deneme):
        p = pd.Series(rastgele_zamanlama(poz.to_numpy(), rng), index=poz.index)
        sonuc[i] = yillik(strateji_getirisi(p, r_endeks, r_nakit))
    return float(np.mean(sonuc < hedef)), sonuc


def nakit_gunluk(idx: pd.DatetimeIndex, faiz: pd.Series | None, fon: pd.Series | None, vergi_orani: float) -> pd.Series:
    vekil = pd.Series(0.0, index=idx)
    if faiz is not None and len(faiz):
        f = faiz[~faiz.index.duplicated(keep="last")].sort_index()
        f = (f / 100 if f.median() > 1 else f).reindex(idx, method="ffill")
        vekil = ((1 + f * FON_VEKIL_ORAN) ** (1 / GUN) - 1).fillna(0.0)
    r = vekil
    if fon is not None and len(fon.dropna()) > 20:
        fon = fon[~fon.index.duplicated(keep="last")].sort_index()
        fg = fon.reindex(idx, method="ffill").pct_change(fill_method=None)
        bas = fon.dropna().index[0]
        r = fg.where((idx > bas + pd.Timedelta(days=7)) & fg.notna(), vekil)
    return r * (1 - vergi_orani)


def degerlendir(kapanis: pd.Series, hacim: pd.Series, r_nakit: pd.Series, deneme: int = DENEME) -> dict:
    s1, s0 = sinyaller(kapanis, hacim)
    r_end = kapanis.pct_change(fill_method=None).fillna(0.0)
    p1, p0 = pozisyon(s1), pozisyon(s0)
    secim = (kapanis.index >= BAS) & (kapanis.index <= BIT)
    r_end, r_nak = r_end[secim], r_nakit.reindex(kapanis.index).fillna(0.0)[secim]
    p1, p0 = p1[secim], p0[secim]
    g1, g0, gb = strateji_getirisi(p1, r_end, r_nak), strateji_getirisi(p0, r_end, r_nak), r_end
    y1p, _ = rastgele_yuzdelik(p1, r_end, r_nak, deneme)
    y0p, _ = rastgele_yuzdelik(p0, r_end, r_nak, deneme)
    yil = len(p1) / GUN
    sonuc = {
        "y1": yillik(g1), "y0": yillik(g0), "yb": yillik(gb), "yn": yillik(r_nak),
        "d1": en_buyuk_dusus(g1), "d0": en_buyuk_dusus(g0), "db": en_buyuk_dusus(gb),
        "pk1": float(p1.mean()), "pk0": float(p0.mean()),
        "gc1": float(p1.diff().abs().sum() / yil), "gc0": float(p0.diff().abs().sum() / yil),
        "yuzde1": y1p, "yuzde0": y0p,
        "alt": [(yillik(g1[(g1.index >= a) & (g1.index <= b)]), yillik(g0[(g0.index >= a) & (g0.index <= b)]),
                 yillik(gb[(gb.index >= a) & (gb.index <= b)])) for a, b in ALT],
        "gun": int(secim.sum()),
    }
    sonuc["gecti"] = bool(sonuc["yuzde1"] >= ESIK and sonuc["y1"] > sonuc["y0"])
    return sonuc


def ozet_metni(s: dict, bilgi: str) -> str:
    p = lambda v: f"%{v*100:.1f}"
    a1, a2 = s["alt"]
    return "\n".join([
        f"Hacim sinyali testi {date.today().isoformat()} (2015-2025, {s['gun']} gün; {bilgi})",
        f"KARAR: {'GEÇTİ' if s['gecti'] else 'GEÇMEDİ'} (S1 rastgele yüzdelik {p(s['yuzde1'])}, eşik %95; S1 > S0: {'evet' if s['y1'] > s['y0'] else 'hayır'})",
        f"Yıllık getiri: S1 {p(s['y1'])} | S0 {p(s['y0'])} | al-tut {p(s['yb'])} | nakit {p(s['yn'])}",
        f"En büyük düşüş: S1 {p(s['d1'])} | S0 {p(s['d0'])} | al-tut {p(s['db'])}",
        f"Piyasada kalma: S1 {p(s['pk1'])} | S0 {p(s['pk0'])}; yılda geçiş: S1 {s['gc1']:.0f} | S0 {s['gc0']:.0f}",
        f"S0 rastgele yüzdelik (bilgi): {p(s['yuzde0'])}",
        f"2015-2019 yıllık: S1 {p(a1[0])} | S0 {p(a1[1])} | al-tut {p(a1[2])}",
        f"2020-2025 yıllık: S1 {p(a2[0])} | S0 {p(a2[1])} | al-tut {p(a2[2])}",
        "Maliyet her geçişte %0,2; fiyat endeksi (temettü yok); nakit katılım fonu, stopaj sonrası.",
        "Yatırım tavsiyesi değildir.",
    ]) + "\n"


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import katilim_fonu, vergi
    from src.temel_skor import kurallari_oku

    if not dg.kayitli_mi(TEST_ADI):
        print("[hata] hacim_sinyali için ön kayıt yok (config/on_kayit.yaml)", file=sys.stderr)
        return 1
    df = bp.Index("XU100").history(period="max")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = df[df.index <= BIT]
    kapanis = pd.to_numeric(df["Close"], errors="coerce")
    hacim = pd.to_numeric(df.get("Volume"), errors="coerce") if "Volume" in df else pd.Series(np.nan, index=df.index)
    hacim = hacim.where(hacim > 0)
    donem = hacim[(hacim.index >= BAS)]
    kapsama = float(donem.notna().mean()) if len(donem) else 0.0
    ilk = kapanis.dropna().index[0].date() if kapanis.notna().any() else None
    if ilk is None or pd.Timestamp(ilk) > BAS - pd.Timedelta(days=300) or kapsama < 0.95:
        metin = (f"Hacim sinyali testi {date.today().isoformat()}: VERİ YETERSİZ. XU100 ilk gün {ilk}, "
                 f"2015+ hacim kapsaması %{kapsama*100:.0f}. Test yapılmadı.\nYatırım tavsiyesi değildir.\n")
    else:
        hacim = hacim.ffill()
        faiz = None
        try:
            f = bp.TCMB().history("policy", period="max")
            sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
            faiz = pd.to_numeric(f[sut[0]], errors="coerce").dropna()
            faiz.index = pd.to_datetime(faiz.index).tz_localize(None)
        except Exception as e:
            print(f"[uyari] politika faizi: {e}", file=sys.stderr)
        fon = None
        try:
            ayar = kurallari_oku()["geri_test"].get("nakit_fon_kodu") or "otomatik"
            _, fon = katilim_fonu.seri(ayar, "2013-01-01")
            if fon is not None:
                fon.index = pd.to_datetime(fon.index).tz_localize(None)
        except Exception as e:
            print(f"[uyari] katılım fonu: {e}", file=sys.stderr)
        r_nakit = nakit_gunluk(kapanis.index, faiz, fon, vergi.fon_orani())
        s = degerlendir(kapanis, hacim, r_nakit)
        bilgi = f"XU100 ilk gün {ilk}, hacim kapsaması %{kapsama*100:.0f}, nakit {'fon' if fon is not None else 'faiz vekili'}"
        metin = ozet_metni(s, bilgi)
    yol = KOK / "raporlar" / f"hacim_sinyali_ozet_{date.today().isoformat()}.txt"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
