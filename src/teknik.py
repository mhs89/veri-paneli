"""Haftalık teknik göstergeler. Yalnızca pandas kullanır; veri kaynağından bağımsızdır.

Girdi: günlük OHLCV DataFrame (Open, High, Low, Close, Volume), tarih indeksli.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd


def haftaliga_cevir(gunluk: pd.DataFrame) -> pd.DataFrame:
    """Günlük veriyi Cuma kapanışlı haftalık mumlara çevirir."""
    return gunluk.resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    ).dropna(subset=["Close"])


def ema(seri: pd.Series, periyot: int) -> pd.Series:
    return seri.ewm(span=periyot, adjust=False, min_periods=periyot).mean()


# RSI ölçeği (10.12.2026, KTLEV): klasik RSI fiyat farkını TL olarak ölçer. Hisse %95 çökünce dipteki günlerin
# TL kayıpları küçük kaldığından RSI 31'in altına inmedi, "aşırı satım" hiç görünmedi. "yuzde" ölçeği farkı
# logaritmik fiyatla (yüzde değişim) alır. src/rsi_testi.py (10.12.2026, ön kayıtlı kural) yüzde ölçeğini
# kabul etmedi: RSI kullanan bir kural kötüleşti. Bu yüzden varsayılan klasik kaldı; yüzde ölçeği yalnız
# açıkça istenince (olcek="yuzde") kullanılır. RSI_OLCEK ortam değişkeni iki ölçeği karşılaştırmak içindir.
RSI_OLCEKLERI = ("fark", "yuzde")
RSI_OLCEK = os.environ.get("RSI_OLCEK", "fark")


def rsi(seri, periyot: int = 14, olcek: str | None = None):
    """Wilder RSI. Seri ya da tablo (sütun başına) alır. olcek: "fark" (klasik, TL farkı) ya da "yuzde"."""
    olcek = olcek or RSI_OLCEK
    if olcek not in RSI_OLCEKLERI:
        raise ValueError(f"bilinmeyen RSI ölçeği: {olcek}")
    if olcek == "yuzde":
        seri = np.log(seri.where(seri > 0))
    degisim = seri.diff()
    kazanc = degisim.clip(lower=0).ewm(alpha=1 / periyot, adjust=False, min_periods=periyot).mean()
    kayip = (-degisim.clip(upper=0)).ewm(alpha=1 / periyot, adjust=False, min_periods=periyot).mean()
    rs = kazanc / kayip
    sonuc = 100 - 100 / (1 + rs)
    # hiç kayıp yoksa 100; hiç hareket yoksa (işlem görmeyen hisse) tanımsız
    return sonuc.where(kayip != 0, 100.0).where(kazanc.notna()).where((kazanc != 0) | (kayip != 0))


def atr(df: pd.DataFrame, periyot: int = 14) -> pd.Series:
    onceki = df["Close"].shift()
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - onceki).abs(), (df["Low"] - onceki).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / periyot, adjust=False, min_periods=periyot).mean()


def atr_stop(giris_fiyati: float, atr_degeri: float, katsayi: float = 2.5, max_kayip: float = 0.10) -> float:
    """ATR tabanlı stop; alıştan en fazla `max_kayip` kadar aşağıda olabilir.

    ATR geniş çıkarsa stop %10 sınırına çekilir (kullanıcı kuralı: hisse başına en fazla %10 kayıp).
    """
    atr_seviyesi = giris_fiyati - katsayi * atr_degeri
    sinir = giris_fiyati * (1 - max_kayip)
    return max(atr_seviyesi, sinir)


def goreceli_guc(hisse: pd.Series, endeks: pd.Series, hafta: int = 26) -> pd.Series:
    """Son `hafta` haftada hissenin getirisi eksi endeksin getirisi (ör. 0.10 = endeksi %10 geçti)."""
    hizali = pd.concat([hisse, endeks], axis=1, join="inner").dropna()
    h, e = hizali.iloc[:, 0], hizali.iloc[:, 1]
    return h.pct_change(hafta) - e.pct_change(hafta)


def ortalama_40h(haftalik_kapanis: pd.Series, hafta: int = 40) -> pd.Series:
    """40 haftalık BASİT ortalama (Cuma kapanışlı haftalık mumlar; içinde bulunulan hafta son günlük kapanışla).

    Kuralların (piyasa kapısı, giriş teyidi, geri testler) kullandığı tek 40 haftalık ortalama budur.
    Ekranda gösterilen her "40 haftalık ortalama" buradan gelmeli (EMA ile karıştırılmasın)."""
    return haftalik_kapanis.rolling(hafta).mean()


def piyasa_rejimi(endeks_haftalik_kapanis: pd.Series, hafta: int = 40) -> str:
    """'yukselis' (endeks 40 haftalık ortalamanın üstünde) veya 'dusus'."""
    ort = ortalama_40h(endeks_haftalik_kapanis, hafta)
    if pd.isna(ort.iloc[-1]):
        return "bilinmiyor"
    return "yukselis" if endeks_haftalik_kapanis.iloc[-1] > ort.iloc[-1] else "dusus"


def piyasa_durumu(endeks_gunluk: pd.DataFrame | None, hafta: int = 40) -> dict:
    """BIST 100'ün yönü: 40 haftalık ortalamaya göre konum ve 3 aylık değişim.
    Kural (config/kurallar.yaml → piyasa_rejimi): endeks ortalamanın altındaysa yeni alım ve EKLE yok."""
    if endeks_gunluk is None or len(endeks_gunluk) < 30:
        return {"rejim": "bilinmiyor", "fark": None, "degisim_3ay": None,
                "metin": "Piyasa yönü: endeks verisi alınamadı."}
    k = haftaliga_cevir(endeks_gunluk)["Close"]
    ort = ortalama_40h(k, hafta).iloc[-1]
    rejim = piyasa_rejimi(k, hafta)
    fark = float(k.iloc[-1] / ort - 1) if pd.notna(ort) else None
    d3 = float(k.iloc[-1] / k.iloc[-14] - 1) if len(k) > 14 else None
    ek = f"; son 3 ayda %{d3*100:+.0f}" if d3 is not None else ""
    if rejim == "dusus":
        metin = (f"Piyasa yönü: **DÜŞÜŞ** (BIST 100, 40 haftalık ortalamanın %{abs(fark)*100:.0f} altında{ek}). "
                 "Kurala göre yeni alım ve pozisyon ekleme yok; mevcutlar tutulur, nakit katılım fonunda bekler.")
    elif rejim == "yukselis":
        metin = f"Piyasa yönü: yükseliş (BIST 100, 40 haftalık ortalamanın %{fark*100:.0f} üstünde{ek})."
    else:
        metin = "Piyasa yönü: bilinmiyor (yeterli endeks verisi yok)."
    return {"rejim": rejim, "fark": fark, "degisim_3ay": d3, "metin": metin,
            "endeks": float(k.iloc[-1]), "ort40h": float(ort) if pd.notna(ort) else None,
            "veri_tarihi": pd.Timestamp(endeks_gunluk.index[-1]).to_pydatetime()}


def teknik_sinyaller(kapanis: pd.Series, hafta: int = 8) -> dict:
    """Son `hafta` haftada 52 hafta zirve kırılımı / Golden Cross (10/40 hafta) oldu mu.
    Filtre testinde (2020-2025) ikisi de küçük ama olumlu fark gösterdi; skorda trend grubuna küçük katkı."""
    onceki_zirve = kapanis.shift(1).rolling(52).max()
    kirilim = (kapanis > onceki_zirve).tail(hafta).any() if len(kapanis) > 53 else False
    s10, s40 = kapanis.rolling(10).mean(), kapanis.rolling(40).mean()
    ust = s10 > s40
    kesis = (ust & ~ust.shift(1, fill_value=True)).tail(hafta).any() if len(kapanis) > 41 else False
    return {"zirve_kirilimi": bool(kirilim), "golden_cross": bool(kesis and ust.iloc[-1])}


def ozet(gunluk: pd.DataFrame, endeks_gunluk: pd.DataFrame | None = None) -> dict:
    """Bir hisse için haftalık teknik özet."""
    hf = haftaliga_cevir(gunluk)
    kapanis = hf["Close"]
    sonuc = {
        "kapanis": float(kapanis.iloc[-1]),
        "ema10h": float(ema(kapanis, 10).iloc[-1]),   # ~50 günlük
        "ema40h": float(ema(kapanis, 40).iloc[-1]),   # ~200 günlük
        "rsi_haftalik": float(rsi(kapanis).iloc[-1]),
        "atr_haftalik": float(atr(hf).iloc[-1]),
        "zirve_26h": float(hf["High"].tail(26).max()),
        "dip_26h": float(hf["Low"].tail(26).min()),
    }
    sonuc["ema40h_ustunde"] = sonuc["kapanis"] > sonuc["ema40h"]
    sonuc.update(teknik_sinyaller(kapanis))
    if endeks_gunluk is not None:
        ek = haftaliga_cevir(endeks_gunluk)["Close"]
        sonuc["goreceli_guc_26h"] = float(goreceli_guc(kapanis, ek).iloc[-1])
        sonuc["piyasa_rejimi"] = piyasa_rejimi(ek)
    return sonuc
