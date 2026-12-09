"""Skor geçmişi: her taramada hisselerin skoru data/skor_gecmisi.csv dosyasına eklenir.

Portföy kararları (ÇIK / EKLE) tek günün skoruyla değil son 4 kaydın ortalamasıyla verilir;
böylece skorun günden güne ±1 oynaması yanlış sinyal üretmez (denetim Y6).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

DOSYA = Path(__file__).resolve().parent.parent / "data" / "skor_gecmisi.csv"


def oku(yol: Path = DOSYA) -> pd.DataFrame:
    if not yol.exists():
        return pd.DataFrame(columns=["tarih", "kod", "skor"])
    return pd.read_csv(yol, dtype={"kod": str})


def kaydet(df: pd.DataFrame, tarih: date | None = None, yol: Path = DOSYA) -> int:
    """df'teki (kod, skor) satırlarını o tarihle ekler; aynı gün + kod varsa yenisi geçerli. Dönüş: yazılan satır."""
    if df is None or df.empty or "skor" not in df:
        return 0
    tarih = (tarih or date.today()).isoformat()
    yeni = df.loc[df["skor"].notna(), ["kod", "skor"]].copy()
    if yeni.empty:
        return 0
    yeni.insert(0, "tarih", tarih)
    eski = oku(yol)
    tum = pd.concat([eski, yeni], ignore_index=True).drop_duplicates(["tarih", "kod"], keep="last")
    yol.parent.mkdir(parents=True, exist_ok=True)
    tum.sort_values(["tarih", "kod"]).to_csv(yol, index=False)
    return len(yeni)


def ortalama(kod: str, guncel: float | None = None, n: int = 4, gecmis: pd.DataFrame | None = None) -> float | None:
    """Son n kaydın ortalama skoru (güncel skor bugünün kaydı yerine geçer). Kayıt yoksa güncel skor."""
    g = oku() if gecmis is None else gecmis
    s = g.loc[g["kod"] == kod].sort_values("tarih")
    degerler = list(pd.to_numeric(s["skor"], errors="coerce").dropna())
    if guncel is not None and not pd.isna(guncel):
        bugun = date.today().isoformat()
        if len(s) and s["tarih"].iloc[-1] == bugun:
            degerler = degerler[:-1]
        degerler.append(float(guncel))
    son = degerler[-n:]
    return round(sum(son) / len(son), 2) if son else None
