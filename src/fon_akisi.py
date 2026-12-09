"""Hisse senedi fonlarına para girişi / çıkışı (TEFAS).

Net akış = bugünkü fon büyüklüğü − dünkü büyüklük × (bugünkü fiyat / dünkü fiyat).
Yani fiyat değişiminden gelen büyüme ayıklanır, geriye yatırımcının koyduğu ya da çektiği para kalır.

TEFAS Nisan 2026'da sistemini yeniledi; fon büyüklüğü geçmişi artık verilmiyor, yalnızca bugünkü büyüklük
alınabiliyor. Bu yüzden büyüklük her iş günü (günlük makro kontrolünde) kaydedilir ve akış bu kayıttan
hesaplanır. Geçmişe dönük test, kayıt yeterince uzadığında (en az ~1 yıl) anlamlı olur.

Sınır: tasfiye edilen fonlar (ör. 2026'da Tera Portföy) listede olmadığı için çıkış olduğundan az görünebilir.

    data/fon_akisi.csv  -> günlük (tarih, kod, fiyat, büyüklük) kaydı
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
ONBELLEK = KOK / "data" / "fon_akisi.csv"
SUTUNLAR = ["tarih", "kod", "fiyat", "buyukluk"]


def _bugun() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=3)).date()   # İstanbul


def _oku(yol: Path | None) -> pd.DataFrame:
    if yol is not None and yol.exists():
        d = pd.read_csv(yol, parse_dates=["tarih"])
        if set(SUTUNLAR) <= set(d.columns):
            return d[SUTUNLAR]
    return pd.DataFrame(columns=SUTUNLAR)


def _ad_hisse_mi(*metinler) -> bool:
    return any("HISSE" in str(m or "").replace("İ", "I").replace("i̇", "i").upper() for m in metinler)


def _bilgi(kod: str) -> dict:
    import borsapy as bp

    return bp.Fund(kod).info


def hisse_fonlari(n: int = 25, yol: Path | None = ONBELLEK, bilgi=_bilgi) -> list[str]:
    """Kayıtta fon varsa aynı fonlar izlenir (seri kopmasın); yoksa TEFAS'taki en büyük n hisse fonu seçilir."""
    kayitli = list(dict.fromkeys(_oku(yol)["kod"].astype(str)))
    if len(kayitli) >= max(1, n // 2):
        return kayitli
    import borsapy as bp

    adaylar = []
    try:
        liste = bp.screen_funds(fund_type="YAT", limit=10000)
        if isinstance(liste, pd.DataFrame):
            liste = liste.to_dict("records")
        for f in liste:
            if f.get("fund_code") and _ad_hisse_mi(f.get("fund_type"), f.get("name")):
                adaylar.append(f["fund_code"])
    except Exception as e:
        print(f"[uyari] fon listesi: {e}", file=sys.stderr)
    boyut = {}
    for kod in adaylar:
        try:
            boyut[kod] = float(bilgi(kod).get("fund_size") or 0)
        except Exception:
            continue
    return sorted((k for k in boyut if boyut[k] > 0), key=boyut.get, reverse=True)[:n]


def kaydet(kodlar: list[str], yol: Path | None = ONBELLEK, bilgi=_bilgi, bugun: date | None = None) -> pd.DataFrame:
    """Her fonun bugünkü fiyat ve büyüklüğünü kayda ekler (hafta sonu eklemez; aynı gün tekrar çalışırsa üzerine yazar)."""
    bugun = bugun or _bugun()
    eski = _oku(yol)
    if bugun.weekday() >= 5:
        return eski
    yeni = []
    for kod in kodlar:
        try:
            b = bilgi(kod)
            fiyat, boy = float(b.get("price") or 0), float(b.get("fund_size") or 0)
            if fiyat > 0 and boy > 0:
                yeni.append({"tarih": pd.Timestamp(bugun), "kod": kod, "fiyat": fiyat, "buyukluk": boy})
        except Exception as e:
            print(f"[uyari] fon {kod}: {type(e).__name__}: {e}", file=sys.stderr)
    tum = pd.concat([eski, pd.DataFrame(yeni, columns=SUTUNLAR)], ignore_index=True)
    tum["tarih"] = pd.to_datetime(tum["tarih"])
    tum = tum.drop_duplicates(["tarih", "kod"], keep="last").sort_values(["kod", "tarih"])
    if yol is not None and yeni:
        yol.parent.mkdir(parents=True, exist_ok=True)
        tum.to_csv(yol, index=False, date_format="%Y-%m-%d")
    print(f"[bilgi] fon akışı kaydı: {len(yeni)} fon eklendi, kayıt {tum['tarih'].min():%d.%m.%Y}'den beri"
          if len(tum) else "[bilgi] fon akışı kaydı boş", file=sys.stderr)
    return tum


def net_akis(gunluk: pd.DataFrame) -> pd.Series:
    """Haftalık (Cuma) toplam net akış, TL. Fon büyüklüğünde %50'den büyük tek günlük sıçramalar
    (birleşme, veri hatası) dışarıda bırakılır."""
    if gunluk is None or gunluk.empty:
        return pd.Series(dtype=float)
    parca = []
    for _, d in gunluk.groupby("kod"):
        d = d.sort_values("tarih").set_index("tarih")
        akis = d["buyukluk"] - d["buyukluk"].shift(1) * d["fiyat"] / d["fiyat"].shift(1)
        oran = (akis / d["buyukluk"].shift(1)).abs()
        parca.append(akis.where(oran < 0.5))
    return pd.concat(parca, axis=1).sum(axis=1, min_count=1).resample("W-FRI").sum(min_count=1)


def haftalik(n: int = 25, yol: Path | None = ONBELLEK, kayit: bool = False) -> pd.Series:
    """Haftalık net akış. kayit=True ise önce bugünkü büyüklükler kaydedilir (günlük makro kontrolü)."""
    if kayit:
        return net_akis(kaydet(hisse_fonlari(n, yol), yol))
    return net_akis(_oku(yol))


def kayit_baslangici(yol: Path | None = ONBELLEK) -> pd.Timestamp | None:
    d = _oku(yol)
    return pd.Timestamp(d["tarih"].min()) if len(d) else None
