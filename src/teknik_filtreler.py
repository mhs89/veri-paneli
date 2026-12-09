"""Teknik alım filtreleri (haftalık veriyle, tüm hisseler için aynı anda).

Haftalık yaklaşık karşılıklar: 50 gün ≈ 10 hafta, 150 gün ≈ 30 hafta, 200 gün ≈ 40 hafta.
Her fonksiyon kapanis / yuksek / dusuk / hacim tablolarından (satır: hafta, sütun: hisse) bir
doğru/yanlış tablosu döndürür: o hafta kapanışında filtre sinyal verdi mi.
"""
from __future__ import annotations

import pandas as pd


def _rsi(k: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    fark = k.diff()
    art = fark.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    azl = (-fark.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + art / azl)


def minervini(k: pd.DataFrame, endeks: pd.Series) -> pd.DataFrame:
    """Mark Minervini trend şablonu (haftalık uyarlama)."""
    s10, s30, s40 = k.rolling(10).mean(), k.rolling(30).mean(), k.rolling(40).mean()
    zirve52, dip52 = k.rolling(52).max(), k.rolling(52).min()
    gg = k.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    return ((k > s30) & (k > s40) & (s30 > s40) & (s40 > s40.shift(4)) & (s10 > s30) & (s10 > s40)
            & (k >= 1.3 * dip52) & (k >= 0.75 * zirve52) & (gg > 0))


def zirve_kirilimi(k: pd.DataFrame, hacim: pd.DataFrame | None = None) -> pd.DataFrame:
    """Kapanış önceki 52 haftanın en yüksek kapanışının üstünde (ilk kırılım haftası)."""
    onceki = k.shift(1).rolling(52).max()
    kirilim = k > onceki
    return kirilim & ~kirilim.shift(1, fill_value=False)


def golden_cross(k: pd.DataFrame) -> pd.DataFrame:
    """10 haftalık (≈50 gün) ortalama 40 haftalığı (≈200 gün) yukarı kesti."""
    s10, s40 = k.rolling(10).mean(), k.rolling(40).mean()
    ust = s10 > s40
    return ust & ~ust.shift(1, fill_value=False) & s40.notna()


def destek_kalkani(k: pd.DataFrame, yakinlik: float = 0.03, rsi_esik: float = 40) -> pd.DataFrame:
    """Fiyat yükselen 40 haftalık ortalamanın %3 yakınında ve haftalık RSI 40'ın altında."""
    s40 = k.rolling(40).mean()
    return ((k / s40 - 1).abs() <= yakinlik) & (s40 > s40.shift(4)) & (_rsi(k) < rsi_esik)


def hacimli_dip(k: pd.DataFrame, hacim: pd.DataFrame, rsi_esik: float = 34, kat: float = 1.5) -> pd.DataFrame:
    """Haftalık RSI 34'ün altında ve hacim 10 haftalık ortalamanın 1,5 katı."""
    return (_rsi(k) < rsi_esik) & (hacim > kat * hacim.shift(1).rolling(10).mean())


def momentum_ilk(k: pd.DataFrame, endeks: pd.Series, n: int = 20) -> pd.DataFrame:
    """Momentum kuralı: 26 haftada endeksi en çok geçen ilk n hisse ve 40 haftalık ortalamanın üstünde."""
    gg = k.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    gg = gg.where(k > k.rolling(40).mean())
    return gg.rank(axis=1, ascending=False) <= n


def spekulatif(k: pd.DataFrame, max_getiri_26h: float = 1.0, max_oynaklik: float = 0.70) -> pd.DataFrame:
    """Spekülatif sayılan hisseler: son 26 haftada %100'den fazla yükselmiş VEYA yıllık oynaklığı %70'in üstünde.
    (Geçmişte de bilinebilen, yalnızca fiyata dayanan ölçüler; F/K ve halka açıklık geçmişte yok.)"""
    getiri = k.pct_change(26, fill_method=None)
    oynaklik = k.pct_change(fill_method=None).rolling(26, min_periods=13).std() * (52 ** 0.5)
    return (getiri > max_getiri_26h) | (oynaklik > max_oynaklik)


def spekulatif_canli(k: pd.DataFrame, endeks: pd.Series, max_goreceli_26h: float = 1.0) -> pd.DataFrame:
    """Canlı taramadaki tanımın fiyat kısmı: son 26 haftada BIST 100'ün %100'den fazla önüne geçmiş.
    (Canlıda ayrıca "skor < 3 veya değer tuzağı" şartı var; geçmiş skor olmadığı için testte uygulanamaz.)"""
    gg = k.pct_change(26, fill_method=None).sub(endeks.pct_change(26), axis=0)
    return gg > max_goreceli_26h



# Tepe / aşırı uzama: "primini yapmış, fiyatlanmış, büyük oyuncular çıkarken girme" (kullanıcı kuralı, 8 Ara 2026).
# Ölçütler ve eşikler test sonuçlarına bakılmadan önce belirlendi.
TEPE_OLCUTLERI = {
    "uzaklik": "fiyat 40 haftalık (≈200 gün) ortalamanın %40'tan fazla üstünde",
    "hiz": "son 13 haftada (≈3 ay) %40'tan fazla yükselmiş",
    "rsi": "haftalık RSI 75'in üstünde",
    "hacim": "fiyat 13 haftalık zirvenin %5 yakınında ama son 4 haftanın hacmi 13 haftalık ortalamanın %80'inden az",
}


def tepe_olcutleri(k: pd.DataFrame, hacim: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    s40 = k.rolling(40, min_periods=30).mean()
    o = {"uzaklik": k > 1.40 * s40,
         "hiz": k.pct_change(13, fill_method=None) > 0.40,
         "rsi": _rsi(k) > 75}
    if hacim is not None:
        h = hacim.reindex(index=k.index, columns=k.columns)
        zirvede = k >= 0.95 * k.rolling(13, min_periods=8).max()
        o["hacim"] = zirvede & (h.rolling(4).mean() < 0.80 * h.rolling(13, min_periods=8).mean())
    return o


def tepe(k: pd.DataFrame, hacim: pd.DataFrame | None = None, en_az: int = 2) -> pd.DataFrame:
    """Tepede / aşırı uzamış: TEPE_OLCUTLERI'nden en az `en_az` tanesi aynı hafta sağlanıyor."""
    o = tepe_olcutleri(k, hacim)
    sayi = sum(v.fillna(False).astype(int) for v in o.values())
    return sayi >= en_az

FILTRELER = {
    "Minervini trend şablonu": lambda d: minervini(d["k"], d["endeks"]),
    "52 hafta zirve kırılımı": lambda d: zirve_kirilimi(d["k"]),
    "Golden Cross (50/200)": lambda d: golden_cross(d["k"]),
    "Destek kalkanı (200 yakını + RSI<40)": lambda d: destek_kalkani(d["k"]),
    "Hacimli dip (RSI<34 + hacim 1,5x)": lambda d: hacimli_dip(d["k"], d["v"]),
}
