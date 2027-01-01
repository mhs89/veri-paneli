"""Sert düşüşte al, %10-20 kârda sat: kısa vade (ön kayıt: dipten_al_sat, 1.1.2027). Yalnız bilgi. Tek koşu, varyant yok.

Ortak hesap. Endeks: src/dipten_endeks.py (dal claude/giris-yollari), hisse: src/dipten_hisse.py (dal claude/genis-sepet).
Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# bak: zirve penceresi, dusus: zirveden düşüş, sek: ilk sıçrama, geri: eski dibe yaklaşma payı, don: dönüş, hedef: kâr, sure: en uzun tutma
ENDEKS = dict(bak=252, dusus=0.15, sek=0.05, geri=0.03, don=0.03, hedef=0.10, sure=63)     # işlem günü
HISSE = dict(bak=52, dusus=0.30, sek=0.10, geri=0.06, don=0.06, hedef=0.20, sure=13)       # hafta
MASRAF = (0.004, 0.009)


def isaretler(c: np.ndarray, p: dict) -> dict:
    """A 'düşünce al': kapanış zirvesinden ilk kez `dusus` aşağıda (düşüş yarıya inmeden yeniden sayılmaz).
    B 'dönüşü gör, al': düşüşün en düşük kapanışı L zirveden `dusus` aşağıda; oradan `sek` sıçradı; yeniden L'nin `geri` yakınına
    indi, L'nin `geri` altına düşmeden, o ikinci dipten `don` yukarı kapandı. Yalnız o güne kadarki kapanışlar kullanılır.
    c: boşluksuz kapanış (baştaki boşluk nan). yoklama: (gün, 'döndü'/'kırıldı') = ikinci dibe inişlerin sonu."""
    n = len(c)
    A, B, L_ = np.zeros(n, bool), np.zeros(n, bool), np.full(n, np.nan)
    yoklama, kurulu, L, asama, R = [], True, np.nan, 0, np.nan
    z = pd.Series(c).rolling(p["bak"] + 1, min_periods=p["bak"] + 1).max().to_numpy()
    for i in range(n):
        x, P = c[i], z[i]
        if np.isnan(P):
            continue
        d = x / P - 1
        if kurulu and d <= -p["dusus"]:
            A[i], kurulu = True, False
        elif d > -p["dusus"] / 2:
            kurulu = True
        if x >= P or np.isnan(L):
            L, asama = x, 0
            continue
        dusmus = L <= (1 - p["dusus"]) * P
        if x < (1 - p["geri"]) * L:
            if asama == 2 and dusmus:
                yoklama.append((i, "kırıldı"))
            L, asama = x, 0
        elif asama == 0:
            L = min(L, x)
            if x >= (1 + p["sek"]) * L:
                asama = 1
        elif asama == 1 and x <= (1 + p["geri"]) * L:
            asama, R = 2, x
        elif asama == 2:
            R = min(R, x)
            if x >= (1 + p["don"]) * R:
                L = min(L, R)
                if dusmus:
                    B[i], L_[i] = True, L
                    yoklama.append((i, "döndü"))
                asama = 0
    return {"A": A, "B": B, "L": L_, "zirve": z, "yoklama": yoklama, "son": (asama, L, R)}


def sonuc(lg: np.ndarray, p: dict, hedef: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Her gün/hafta kapanışında alınsa: (kaç dönem sonra satıldı, kazanç, yoldaki en derin kayıp). Hedef emirle satılır: kazanç = hedef.
    Hedefe `sure` içinde gelmezse süre sonunda o günün kapanışında. Süresi dolmamışlar nan. lg: birikimli log değer (n,) ya da (n, k)."""
    h = p["hedef"] if hedef is None else hedef
    n, s = len(lg), p["sure"]
    sh = np.full(lg.shape, np.nan)
    gn, dp = sh.copy(), np.zeros(lg.shape)
    acik = ~np.isnan(lg)
    for a in range(1, s + 1):
        g = np.full(lg.shape, np.nan)
        g[:n - a] = np.expm1(lg[a:] - lg[:n - a])
        dp = np.where(acik, np.fmin(dp, g), dp)
        vur = acik & (g >= h)
        sh[vur], gn[vur] = a, h
        acik &= ~vur
        if a == s:
            son = acik & ~np.isnan(g)
            sh[son], gn[son] = a, g[son]
    dp[np.isnan(gn)] = np.nan
    return sh, gn, dp


def yillik(a: float, yil: float) -> float:
    return float(a ** (1 / yil) - 1)


def yaz(x) -> str:
    return f"{x * 100:+.1f}"
