"""İleri kaydın aylık TÜFE'si: önce normal kaynak, inmezse EVDS, o da yoksa boş (config/ileri_kayit_2027_tufe.yaml, 24.12.2026).

TÜFE hisse seçiminde kullanılmaz, yalnız getiriyle kıyaslanır; bu yüzden inmemesi ayın kaydını durdurmaz.
"""
from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

TANIM = Path(__file__).resolve().parent.parent / "config" / "ileri_kayit_2027_tufe.yaml"
NORMAL, YEDEK = "TCMB tablosu", "EVDS"


def tanim() -> dict:
    import yaml

    return yaml.safe_load(TANIM.read_text(encoding="utf-8"))


def evds_aylik(baslangic: str, indir=None, bugun: pd.Timestamp | None = None) -> pd.DataFrame | None:
    """EVDS endekslerinden aylık değişim (%), normal kaynağın biçiminde. Ay eksikse ya da seri eskiyse None."""
    from src import evds

    ilk = pd.Timestamp(baslangic).to_period("M")
    bas = f"{(ilk - 2).to_timestamp():01-%m-%Y}"
    kodlar = (evds.MAKRO_ARSIV["tufe"], evds.MAKRO["tufe"][0])
    parca = [evds.cek({"tufe": k}, bas=bas, indir=indir, ek="&frequency=5&aggregationTypes=avg") for k in kodlar]
    # Eski (2003=100) serinin sayıları büyük olduğu için iki haneli endeksten çıkan oran daha kesin: varsa o kullanılır
    oran = None
    for s in parca:
        if s is None or s["tufe"].dropna().empty:
            continue
        s = s["tufe"].dropna()
        s.index = s.index.to_period("M")
        s = s.reindex(pd.period_range(s.index[0], s.index[-1], freq="M"))
        d = (s.pct_change(fill_method=None) * 100).round(2).iloc[1:]
        oran = d if oran is None else oran.combine_first(d)
    if oran is None:
        return None
    oran = oran[oran.index >= ilk]
    simdi = (bugun or pd.Timestamp.today()).to_period("M")
    if oran.empty or oran.index[0] != ilk or oran.isna().any() or len(oran) != (oran.index[-1] - ilk).n + 1:
        print("[uyari] EVDS TÜFE'sinde eksik ay var, kullanılmadı", file=sys.stderr)
        return None
    if (simdi - oran.index[-1]).n > tanim()["en_eski_son_ay"]:
        print(f"[uyari] EVDS TÜFE'si eski (son ay {oran.index[-1]}), kullanılmadı", file=sys.stderr)
        return None
    return pd.DataFrame({"MonthlyInflation": oran.to_numpy()}, index=oran.index.to_timestamp())


def _bos(baslangic: str) -> pd.DataFrame:
    idx = pd.date_range(pd.Timestamp(baslangic).replace(day=1), pd.Timestamp.today(), freq="MS")
    return pd.DataFrame({"MonthlyInflation": float("nan")}, index=idx)


@contextmanager
def yedekli(bekle: float = 5.0):
    """İçeride bp.Inflation().tufe hata vermez. Verilen sözlüğe kullanılan kaynak ve son ay yazılır.

    toplam_getiri.uzun_veri_toplam eski testlerin de ortak kodu olduğu için değiştirilmedi; kaynak burada, yalnız ileri kaydın
    veri çekimi sürerken yedekli olanla değiştirilir."""
    import borsapy as bp

    asil, bilgi = bp.Inflation, {"kaynak": None, "son_ay": None}

    def yaz(kaynak, df):
        bilgi.update(kaynak=kaynak, son_ay=str(pd.Timestamp(max(df.index)).to_period("M")))
        return df

    class Yedekli:
        def tufe(self, start: str, **k):
            dene = tanim()["dene"]
            for i in range(dene):
                try:
                    df = asil().tufe(start=start, **k)
                    if len(df) and df["MonthlyInflation"].notna().all():
                        return yaz(NORMAL, df)
                    raise ValueError("boş ya da eksik tablo")
                except Exception as e:
                    print(f"[uyari] TÜFE alınamadı ({i + 1}. deneme): {type(e).__name__}", file=sys.stderr)
                if i + 1 < dene:
                    time.sleep(bekle * (i + 1))
            try:
                df = evds_aylik(start)
            except Exception as e:
                print(f"[uyari] EVDS TÜFE: {type(e).__name__}", file=sys.stderr)
                df = None
            if df is not None:
                return yaz(YEDEK, df)
            bilgi.update(kaynak=None, son_ay=None)
            return _bos(start)

    bp.Inflation = Yedekli
    try:
        yield bilgi
    finally:
        bp.Inflation = asil


def satir(bilgi: dict | None) -> str:
    """Rapor ve prova satırı."""
    if not bilgi or not bilgi.get("kaynak"):
        return "Enflasyon verisi inmedi: reel getiri boş, veri gelince kendiliğinden dolar (seçilen hisseleri etkilemez)."
    from src.dengeleme_kosulu import ay_yaz
    return f"Enflasyon: {bilgi['kaynak']}{' (yedek)' if bilgi['kaynak'] == YEDEK else ''}, son ay {ay_yaz(bilgi['son_ay'])}."


def karsilastir(baslangic: str = "2024-01-01") -> dict | None:
    """İki kaynağın aynı ayları: ay sayısı, farklı ay, en büyük fark (puan), son ayları. Biri yoksa None."""
    import borsapy as bp

    try:
        a = bp.Inflation().tufe(start=baslangic)["MonthlyInflation"]
        a.index = pd.to_datetime(a.index).tz_localize(None).to_period("M")
    except Exception as e:
        print(f"[uyari] TÜFE karşılaştırması: {type(e).__name__}", file=sys.stderr)
        return None
    b = evds_aylik(baslangic)
    if b is None:
        return None
    b = b["MonthlyInflation"]
    b.index = b.index.to_period("M")
    f = (a.sort_index() - b).dropna().abs().round(4)
    if f.empty:
        return None
    ortak = f.index
    toplam = lambda s: float((1 + s[ortak] / 100).prod() - 1)
    return {"ay": len(f), "farkli": int((f > 0).sum()), "en_buyuk": float(f.max()), "en_buyuk_ay": str(f.idxmax()),
            "son": (str(a.index.max()), str(b.index.max())), "birikimli_fark": toplam(a.sort_index()) - toplam(b)}
