"""Günün en çok yükselen ve düşen hisseleri: TradingView'in BIST tarama servisinden tek istekle bütün hisseler.

    python -m src.gun_hareketleri   -> kısa özet (hisse sayısı, gün, ilk 3'er)

Değişim önceki kapanışa göredir (bedelsiz/bölünme düzeltilmiş). Veri yaklaşık 15 dk gecikmeli olabilir.
Yalnız bilgi: puan, liste ve sepet kullanmaz. Aynı tablo telefon bildirimlerinde de kullanılır (src/bildirim.py).
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

ADRES = "https://scanner.tradingview.com/turkey/scan"
SUTUN = {"name": "kod", "close": "fiyat", "change": "degisim", "Value.Traded": "islem_tl", "time": "bar"}
TR = ZoneInfo("Europe/Istanbul")
EN_AZ_HISSE = 300      # bundan az hisse gelirse yanıt eksik sayılır
SINIR = 0.105          # günlük fiyat sınırı %10; üstü yeni halka arz, sınırsız pazar ya da düzeltme hatası olabilir


def ham() -> dict:
    import httpx

    r = httpx.post(ADRES, timeout=10, headers={"User-Agent": "Mozilla/5.0"}, json={
        "filter": [{"left": "type", "operation": "in_range", "right": ["stock"]},
                   {"left": "exchange", "operation": "equal", "right": "BIST"}],
        "markets": ["turkey"], "columns": list(SUTUN), "range": [0, 1500],
        "sort": {"sortBy": "name", "sortOrder": "asc"}})
    r.raise_for_status()
    return r.json()


def tablo(veri: dict) -> pd.DataFrame:
    """index kod; fiyat (TL), degisim (oran), islem_tl, gun (o hissenin son işlem günü)."""
    satir = [dict(zip(SUTUN.values(), x.get("d") or [])) for x in veri.get("data") or []]
    df = pd.DataFrame(satir, columns=list(SUTUN.values()))
    for c in ("fiyat", "degisim", "islem_tl", "bar"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["kod"] = df["kod"].astype(str).str.upper()
    df["degisim"] = df["degisim"] / 100
    df["gun"] = [None if pd.isna(t) else datetime.fromtimestamp(float(t), TR).date() for t in df["bar"]]
    return df.dropna(subset=["fiyat", "degisim"]).drop_duplicates("kod").set_index("kod")[["fiyat", "degisim", "islem_tl", "gun"]]


def cek() -> pd.DataFrame:
    df = tablo(ham())
    if len(df) < EN_AZ_HISSE:
        raise RuntimeError(f"BIST taraması eksik geldi ({len(df)} hisse)")
    return df


def son_gun(df: pd.DataFrame) -> date | None:
    """Hisselerin çoğunun son işlem günü (piyasanın son günü)."""
    g = df["gun"].dropna()
    return g.mode().iloc[-1] if len(g) else None


def uclar(df: pd.DataFrame, n: int = 10, uyeler: set[str] | None = None) -> dict:
    """{gun, yukselen, dusen, hisse}: o gün işlem gören hisselerden uçtaki n'er; eşitlikte işlem hacmi büyük olan önce.
    uyeler verilirse (BIST Tüm endeksi) yalnız onlar."""
    gun = son_gun(df)
    d = df[(df["gun"] == gun) & (df["islem_tl"].fillna(0) > 0)]
    if uyeler and len(uyeler) >= EN_AZ_HISSE:
        d = d[d.index.isin(uyeler)]
    yuk = d[d["degisim"] > 0].sort_values(["degisim", "islem_tl"], ascending=[False, False]).head(n)
    dus = d[d["degisim"] < 0].sort_values(["degisim", "islem_tl"], ascending=[True, False]).head(n)
    return {"gun": gun, "yukselen": yuk, "dusen": dus, "hisse": len(d)}


def main() -> int:
    df = cek()
    u = uclar(df)
    y = lambda t: ", ".join(f"{k} %{r['degisim'] * 100:+.1f}" for k, r in t.head(3).iterrows())
    print(f"BIST: {len(df)} hisse, son gün {u['gun']}, o gün işlem gören {u['hisse']}; günü boş {int(df['gun'].isna().sum())}, "
          f"sınır üstü {int((df['degisim'].abs() > SINIR).sum())}")
    print(f"Yükselen: {y(u['yukselen'])}\nDüşen: {y(u['dusen'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
