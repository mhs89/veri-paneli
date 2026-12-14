"""Uzun süre kötü giden BIST 100 (dolar bazında) sonra ne zaman topladı? Yalnız analiz, kural değil.

Ön kayıt: config/on_kayit.yaml "dusus_toparlanma" (14.12.2026). Ay sonu kapanışları, BIST 100 / USDTRY.
Kötü ay: son 24 ay dolar getirisi <= 0 VEYA önceki zirveden en az %40 aşağıda. Art arda kötü aylar bir dönemdir.
Her dönem için ilk kötü aydan sonraki 12 ve 24 ay getirisi ve sonraki 24 ayın dibinin kaç ay sonra geldiği.
Karşılaştırma: tüm kötü ayların ortalama sonraki getirisi ile tüm ayların ortalaması (örtüşen pencereler).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

PENCERE = 24
DUSUS = 0.40
ILERI = (12, 24)
OZET = Path("raporlar/dusus_toparlanma_ozet.txt")


def kotu_aylar(usd: pd.Series) -> pd.DataFrame:
    usd = usd.dropna()
    df = pd.DataFrame({"usd": usd})
    df["g24"] = usd / usd.shift(PENCERE) - 1
    df["dusus"] = usd / usd.cummax() - 1
    df["kotu"] = (df["g24"] <= 0) | (df["dusus"] <= -DUSUS)
    for n in ILERI:
        df[f"i{n}"] = usd.shift(-n) / usd - 1
    return df


def donemler(df: pd.DataFrame) -> list[dict]:
    sonuc, bas = [], None
    idx = list(df.index)
    for i, t in enumerate(idx):
        if df.at[t, "kotu"] and bas is None:
            bas = i
        if bas is not None and (not df.at[t, "kotu"] or i == len(idx) - 1):
            son = i - 1 if not df.at[t, "kotu"] else i
            b = idx[bas]
            sonra = df["usd"].iloc[bas: bas + PENCERE + 1]
            sonuc.append({
                "bas": b, "son": idx[son], "ay": son - bas + 1,
                "i12": df.at[b, "i12"], "i24": df.at[b, "i24"],
                "dip_ay": int(sonra.values.argmin()), "dip": sonra.min() / sonra.iloc[0] - 1,
            })
            bas = None
    return sonuc


def _y(x) -> str:
    return "yok" if pd.isna(x) else f"{x * 100:+.0f}%".replace(".", ",")


def ozet(df: pd.DataFrame, dn: list[dict]) -> list[str]:
    k = df[df["kotu"]]
    satir = [f"BIST 100 dolar bazında, ay sonu {df.index[0]:%Y-%m} – {df.index[-1]:%Y-%m}. "
             f"Kötü ay: 24 ay getirisi <= 0 veya zirveden %40+ aşağı. Kötü ay payı {df['kotu'].mean() * 100:.0f}%; "
             f"veri kontrolü: en büyük aylık hareket {_y(df['usd'].pct_change().abs().max())}."]
    for d in dn:
        satir.append(f"{d['bas']:%Y-%m}→{d['son']:%Y-%m} ({d['ay']} ay): sonraki 12 ay {_y(d['i12'])}, 24 ay {_y(d['i24'])}; "
                     f"24 ay içindeki dip {d['dip_ay']}. ayda ({_y(d['dip'])})")
    for n in ILERI:
        satir.append(f"Ortalama sonraki {n} ay: kötü aylardan sonra {_y(k[f'i{n}'].mean())} "
                     f"(pozitif oran {k[f'i{n}'].dropna().gt(0).mean() * 100:.0f}%), tüm aylar {_y(df[f'i{n}'].mean())} "
                     f"(pozitif oran {df[f'i{n}'].dropna().gt(0).mean() * 100:.0f}%)")
    s = df.iloc[-1]
    satir.append(f"Bugün ({df.index[-1]:%Y-%m}): 24 ay {_y(s['g24'])}, zirveden {_y(s['dusus'])} → "
                 f"{'kötü dönem içinde' if s['kotu'] else 'kötü dönem değil'}.")
    satir.append("Örtüşen pencereler, az bağımsız dönem: kanıt değil, yalnız bilgi. Yatırım tavsiyesi değildir.")
    return satir


def _veri() -> pd.Series:
    import yfinance as yf

    def ay(kod):
        s = yf.download(kod, period="max", auto_adjust=False, progress=False, timeout=30)["Close"].squeeze()
        s.index = pd.to_datetime(s.index).tz_localize(None)
        return s.resample("ME").last()

    x, k = ay("XU100.IS"), ay("TRY=X")
    return (x / k).dropna()


def main() -> None:
    df = kotu_aylar(_veri())
    satir = ozet(df, donemler(df))
    OZET.parent.mkdir(parents=True, exist_ok=True)
    OZET.write_text("\n".join(satir) + "\n", encoding="utf-8")
    print("\n".join(satir))


if __name__ == "__main__":
    main()
