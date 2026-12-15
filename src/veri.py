"""Veri katmanı: borsapy ile fiyat geçmişi, yerel önbellek ve yfinance ile çapraz kontrol.

Kullanım:
    python -m src.veri THYAO
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
import time

import pandas as pd

ONBELLEK = Path(".cache")


def _onbellek_yolu(kod: str, periyot: str) -> Path:
    return ONBELLEK / f"{kod}_{periyot}_{date.today().isoformat()}.parquet"


def onbellek_tazele(kod: str, periyot: str, azami_yas_dk: float) -> bool:
    """Günün önbellek dosyası azami_yas_dk'dan eskiyse siler (sonraki fiyat_gecmisi yeniden indirir)."""
    yol = _onbellek_yolu(kod, periyot)
    try:
        if yol.exists() and time.time() - yol.stat().st_mtime >= azami_yas_dk * 60:
            yol.unlink()
            return True
    except OSError:
        pass
    return False


def fiyat_gecmisi(kod: str, periyot: str = "5y", onbellek: bool = True,
                  azami_yas_dk: float | None = None) -> pd.DataFrame:
    """Günlük OHLCV. Aynı gün içinde tekrar istenirse önbellekten okunur.

    azami_yas_dk: önbellek dosyası bundan eskiyse yeniden indirilir (uygulama: seans içinde günün fiyatı
    güncel kalsın; 14.12.2026'da sabah yazılan dosya gün boyu cuma kapanışını gösteriyordu)."""
    yol = _onbellek_yolu(kod, periyot)
    if onbellek and yol.exists() and (azami_yas_dk is None
                                      or time.time() - yol.stat().st_mtime < azami_yas_dk * 60):
        return pd.read_parquet(yol)

    import borsapy as bp

    df = bp.Ticker(kod).history(period=periyot, interval="1d")
    df = kurumsal_islem_duzelt(_standartlastir(df), kod)
    if onbellek:
        ONBELLEK.mkdir(exist_ok=True)
        try:
            df.to_parquet(yol)
        except ImportError:  # pyarrow yoksa önbelleksiz devam
            pass
    return df


# BIST günlük fiyat sınırı 13.03.2020'den beri ±%10; öncesinde ±%20 (Yıldız) / ±%15 (Ana pazar).
# Sınırın çok dışındaki tek günlük sıçrama gerçek hareket olamaz: düzeltilmemiş bedelsiz/bölünmedir.
# Eşik o günün sınırına göre seçilir; aksi halde 2020 öncesi gerçek %20'lik günler bedelsiz sanılıyordu.
LIMIT_DEGISIM = pd.Timestamp("2020-03-13")
ALT_ESIK, UST_ESIK = 0.85, 1.18            # 13.03.2020 ve sonrası (±%10 sınır)
ESKI_ALT_ESIK, ESKI_UST_ESIK = 0.75, 1.25  # öncesi (±%20 sınır)
AZAMI_GUN_ARASI = 5  # daha uzun veri boşluğundaki (işlem durdurma) sıçrama gerçek hareket sayılır


def kurumsal_islem_duzelt(df: pd.DataFrame, kod: str = "") -> pd.DataFrame:
    """Düzeltilmemiş bölünmeleri (bedelsiz vb.) geriye dönük düzeltir: o günden önceki fiyatlar
    açılıştaki boşluk oranıyla çarpılır, hacim ters orantılı düzeltilir."""
    if df is None or len(df) < 2 or "Close" not in df:
        return df
    df = df.copy()
    onceki = df["Close"].shift(1)
    oran = df["Close"] / onceki
    try:
        eski = pd.Series(pd.to_datetime(df.index) < LIMIT_DEGISIM, index=df.index)
    except (TypeError, ValueError):
        eski = pd.Series(False, index=df.index)
    alt = eski.map({True: ESKI_ALT_ESIK, False: ALT_ESIK})
    ust = eski.map({True: ESKI_UST_ESIK, False: UST_ESIK})
    for t in df.index[(oran < alt) | (oran > ust)]:
        i = df.index.get_loc(t)
        try:
            if (pd.Timestamp(t) - pd.Timestamp(df.index[i - 1])).days > AZAMI_GUN_ARASI:
                continue
        except (TypeError, ValueError):
            pass
        acilis = df["Open"].iloc[i] if "Open" in df and pd.notna(df["Open"].iloc[i]) else df["Close"].iloc[i]
        carpan = acilis / df["Close"].iloc[i - 1]
        if not (carpan < alt.iloc[i] or carpan > ust.iloc[i]):
            carpan = df["Close"].iloc[i] / df["Close"].iloc[i - 1]
        fiyat_sut = [c for c in ("Open", "High", "Low", "Close") if c in df]
        df.loc[df.index[:i], fiyat_sut] = df.loc[df.index[:i], fiyat_sut] * carpan
        if "Volume" in df:
            df.loc[df.index[:i], "Volume"] = df.loc[df.index[:i], "Volume"] / carpan
        print(f"[bilgi] {kod} {t:%Y-%m-%d}: tek günde x{carpan:.2f} sıçrama, sermaye işlemi sayılıp geçmiş düzeltildi",
              file=sys.stderr)
    return df


def endeks_gecmisi(kod: str = "XU100", periyot: str = "5y") -> pd.DataFrame:
    import borsapy as bp

    return _standartlastir(bp.Index(kod).history(period=periyot))


def yfinance_gecmisi(kod: str, periyot: str = "6mo") -> pd.DataFrame:
    """Çapraz kontrol için Yahoo verisi (BIST kodlarına .IS eklenir)."""
    import yfinance as yf

    df = yf.Ticker(f"{kod}.IS").history(period=periyot, auto_adjust=False)
    return _standartlastir(df)


def _standartlastir(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.title)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df[[c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]]


def capraz_kontrol(a: pd.DataFrame, b: pd.DataFrame, esik: float = 0.02) -> pd.DataFrame:
    """İki kaynağın kapanış fiyatlarını karşılaştırır; farkı eşiği aşan günleri döndürür."""
    ortak = a[["Close"]].join(b[["Close"]], how="inner", lsuffix="_a", rsuffix="_b")
    ortak["fark"] = (ortak["Close_a"] / ortak["Close_b"] - 1).abs()
    return ortak[ortak["fark"] > esik]


def main(argv: list[str]) -> int:
    kod = (argv[1] if len(argv) > 1 else "THYAO").upper()
    bp_df = fiyat_gecmisi(kod, "6mo", onbellek=False)
    print(f"{kod} borsapy son kapanış: {bp_df['Close'].iloc[-1]:.2f} ({bp_df.index[-1].date()})")
    try:
        yf_df = yfinance_gecmisi(kod)
        sorunlu = capraz_kontrol(bp_df, yf_df)
        print(f"yfinance son kapanış: {yf_df['Close'].iloc[-1]:.2f}; %2'den fazla farklı gün: {len(sorunlu)}")
    except Exception as e:  # yfinance yedek kaynak, hata ana akışı durdurmaz
        print(f"yfinance kontrolü yapılamadı: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
