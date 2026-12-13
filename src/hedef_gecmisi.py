"""Kurum hedef fiyatı geçmişi (13.12.2026, kullanıcı onayı "Böyle yapalım").

Neden: skordaki "kurum hedef revizyonu" başlığı hiç dolmuyordu, çünkü hedeflerin geçmişi tutulmuyordu.
Bu modül her iş günü hedefleri kaydeder: data/hedef_gecmisi.csv (gizli repo).
- hedef_isy: İş Yatırım hedefi, tarama ekranından tek sorguda tüm kapsanan hisseler
- hedef_ort / dusuk / yuksek, kurum_al/tut/sat: hedeffiyat.com.tr ortalaması (borsapy), İş Yatırım'ın
  kapsadığı hisseler + takip listesi için hisse hisse
PUANA GİRMEZ. 1-3 ay kayıt birikince `yon()` ile hedef yönü hesaplanır; önce yalnız izlenir,
puana girmesi ayrı ön kayıtlı test ister.
Komut: python -m src.hedef_gecmisi
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "hedef_gecmisi.csv"
SUTUNLAR = ["tarih", "kod", "hedef_ort", "hedef_dusuk", "hedef_yuksek", "kurum_al", "kurum_tut", "kurum_sat", "hedef_isy"]
ESIK = 0.02   # yön: hedef ortalaması %2'den fazla değiştiyse yukarı/aşağı


def oku(yol: Path = DOSYA) -> pd.DataFrame:
    if not yol.exists():
        return pd.DataFrame(columns=SUTUNLAR)
    return pd.read_csv(yol, dtype={"kod": str})


def kaydet(yeni: pd.DataFrame, tarih: date | None = None, yol: Path = DOSYA) -> int:
    """Satırları o günün tarihiyle ekler; aynı gün + kod varsa yenisi geçerli."""
    if yeni is None or yeni.empty:
        return 0
    yeni = yeni.copy()
    yeni["tarih"] = (tarih or date.today()).isoformat()
    yeni = yeni.reindex(columns=SUTUNLAR)
    yeni = yeni[yeni[["hedef_ort", "hedef_isy"]].notna().any(axis=1)]
    if yeni.empty:
        return 0
    tum = pd.concat([oku(yol), yeni], ignore_index=True).drop_duplicates(["tarih", "kod"], keep="last")
    yol.parent.mkdir(parents=True, exist_ok=True)
    tum.sort_values(["tarih", "kod"]).to_csv(yol, index=False, float_format="%.4f")
    return len(yeni)


def yon(kod: str, gun: int = 30, gecmis: pd.DataFrame | None = None, bugun: date | None = None) -> int | None:
    """Son kayıt ile ~`gun` gün önceki kayıt arasında hedef ortalamasının yönü: +1 / 0 / -1; veri yetmezse None.
    hedef_ort yoksa İş Yatırım hedefine bakar."""
    g = oku() if gecmis is None else gecmis
    s = g[g["kod"] == kod].copy()
    if s.empty:
        return None
    s["tarih"] = pd.to_datetime(s["tarih"])
    s = s.sort_values("tarih")
    son = s.iloc[-1]
    sinir = pd.Timestamp(bugun or son["tarih"]) - pd.Timedelta(days=gun)
    once = s[s["tarih"] <= sinir]
    if once.empty:
        return None
    once = once.iloc[-1]
    for sut in ("hedef_ort", "hedef_isy"):
        a, b = pd.to_numeric(once[sut], errors="coerce"), pd.to_numeric(son[sut], errors="coerce")
        if pd.notna(a) and pd.notna(b) and a > 0:
            d = b / a - 1
            return 1 if d > ESIK else (-1 if d < -ESIK else 0)
    return None


def _isy_hedefleri() -> pd.Series:
    from src import evren
    from borsapy._providers.isyatirim_screener import get_screener_provider

    kimlik = get_screener_provider().CRITERIA_MAP.get("target_price")
    ham = evren._ekran("target_price")
    sutun = next((c for c in (f"criteria_{kimlik}", "target_price") if c in ham.columns), None)
    if sutun is None or ham.empty:
        return pd.Series(dtype=float)
    s = pd.to_numeric(ham.set_index("symbol")[sutun], errors="coerce").dropna()
    return s[~s.index.duplicated()]


def _tek(kod: str) -> dict:
    import borsapy as bp

    t = bp.Ticker(kod)
    satir: dict = {"kod": kod}
    try:
        h = t.analyst_price_targets or {}
        if h.get("mean"):
            satir.update(hedef_ort=h["mean"], hedef_dusuk=h.get("low"), hedef_yuksek=h.get("high"))
    except Exception as e:
        print(f"[uyari] {kod} hedef: {type(e).__name__}", file=sys.stderr)
    try:
        o = t.recommendations_summary or {}
        if sum(o.values()):
            satir.update(kurum_al=o.get("strongBuy", 0) + o.get("buy", 0), kurum_tut=o.get("hold", 0),
                         kurum_sat=o.get("sell", 0) + o.get("strongSell", 0))
    except Exception as e:
        print(f"[uyari] {kod} öneri: {type(e).__name__}", file=sys.stderr)
    return satir


def topla(paralel: int = 6) -> pd.DataFrame:
    try:
        isy = _isy_hedefleri()
    except Exception as e:
        print(f"[uyari] İş Yatırım hedefleri: {e}", file=sys.stderr)
        isy = pd.Series(dtype=float)
    try:
        from src import tarama
        takip = tarama.takip_listesi()
    except Exception:
        takip = []
    kodlar = sorted(set(isy.index) | set(takip))
    with ThreadPoolExecutor(max_workers=paralel) as ex:
        satirlar = list(ex.map(_tek, kodlar))
    df = pd.DataFrame(satirlar, columns=[c for c in SUTUNLAR if c != "tarih"])
    df["hedef_isy"] = df["kod"].map(isy)
    return df


def main() -> int:
    df = topla()
    n = kaydet(df)
    g = oku()
    print(f"Hedef geçmişi: bugün {n} hisse ({df['hedef_ort'].notna().sum()} ortalama hedef, "
          f"{df['hedef_isy'].notna().sum()} İş Yatırım hedefi); dosyada {g['tarih'].nunique()} gün.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
