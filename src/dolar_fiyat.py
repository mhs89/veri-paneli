"""Hissenin dolar fiyatı, verinin yettiği en uzun geçmişle (02.01.2027). Mustafa: "acaba dolar bazlı mı kontrol etseydik", "Evet, şimdi ekle".

Yalnız bilgi: puana, listelere, sepete girmez. Dolarda ucuz olmak tek başına alım nedeni değildir: 15.12.2026 testinde iyi
puanlı hisseler arasında dolarda en ucuz olanlar rastgele seçimden ayrılmadı (DURUM.md).

Fiyat: TradingView günlük kapanışı, bölünme, bedelsiz ve bedelliye göre düzeltilmiş, temettü dahil değil. Uzun geçmiş
02.01.2027'de iki kaynakla sınandı; kaynağın düzeltmediği işlemler ve doğrulanamayan eski dönemler config/dolar_fiyat.yaml'da.
(veri.kurumsal_islem_duzelt burada kullanılmaz: uzun geçmişte elle doğrulanmış düzeltmeler config/dolar_fiyat.yaml'da; temettü düşüşü yerinde kalır.)
Kur: aynı günün dolar/TL kapanışı (piyasa.fx_gecmis). Haftanın son kapanışı çizilir.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

AYAR = Path(__file__).resolve().parent.parent / "config" / "dolar_fiyat.yaml"
SINANDI = "2027-01-01"      # uzun geçmiş bu güne kadar sınandı; sonrasında yalnız bariz bölünme kendiliğinden düzeltilir
BOLUNME = (0.70, 1.40)      # bir günde bunun dışına çıkan kapanış (sınır ±%10; en büyük temettüler %20-30)

BAS = "2005-01-01"          # altı sıfır bu gün atıldı; öncesi ayrı para birimi
KUR_BOSLUK = 7              # gün: bundan eski kurla çevrilmez
EN_AZ_HAFTA = 156           # üç yıldan kısa geçmişte "kendi geçmişine göre" denmez
ALT_PAY, UST_PAY = 0.20, 0.80     # haftaların bu payı bugünden ucuzsa: düşük / yüksek


@lru_cache(maxsize=1)
def ayar() -> dict:
    return yaml.safe_load(AYAR.read_text(encoding="utf-8")) or {}


def duzelt(kod: str, tl: pd.Series, a: dict | None = None) -> pd.Series:
    """Doğrulanmış düzeltmeler: bozuk günler atılır, eksik sermaye işlemleri uygulanır, doğrulanamayan eski dönem kesilir."""
    a = ayar() if a is None else a
    tl = tl.drop([t for t in map(pd.Timestamp, (a.get("atla") or {}).get(kod, ())) if t in tl.index]).astype(float)
    for gun, c in ((a.get("carpan") or {}).get(kod) or {}).items():
        tl[tl.index < pd.Timestamp(gun)] *= c
    oran = tl / tl.shift(1)
    for t in oran.index[((oran < BOLUNME[0]) | (oran > BOLUNME[1])) & (oran.index > pd.Timestamp(SINANDI))]:
        tl[tl.index < t] *= oran[t]
    return tl[tl.index >= pd.Timestamp((a.get("baslangic") or {}).get(kod, BAS))]


def kesik(kod: str) -> bool:
    return kod in (ayar().get("baslangic") or {})


def fiyat(kod: str) -> pd.Series:
    """Günlük kapanış, 2005'ten (ya da halka arzdan) beri."""
    import borsapy as bp

    from src import veri
    d = veri._standartlastir(bp.Ticker(kod).history(start=BAS, interval="1d"))
    return duzelt(kod, pd.to_numeric(d["Close"], errors="coerce").dropna())


def kur() -> pd.Series:
    from src import piyasa
    return piyasa.fx_gecmis("USD", baslangic=BAS)


def seri(tl: pd.Series, usd: pd.Series) -> pd.DataFrame:
    """Haftalık (tarih, tl, kur, dolar); tarih o haftanın son işlem günüdür."""
    tl = pd.to_numeric(tl, errors="coerce").dropna()
    tl = tl[(tl > 0) & (tl.index >= pd.Timestamp(BAS))].sort_index()
    usd = pd.to_numeric(usd, errors="coerce").dropna()
    usd = usd[usd > 0].sort_index()
    if tl.empty or usd.empty:
        return pd.DataFrame(columns=["tarih", "tl", "kur", "dolar"])
    d = pd.merge_asof(tl.rename("tl").rename_axis("tarih").reset_index(), usd.rename("kur").rename_axis("tarih").reset_index(),
                      on="tarih", tolerance=pd.Timedelta(days=KUR_BOSLUK)).dropna()
    d["dolar"] = d["tl"] / d["kur"]
    return d.groupby(d["tarih"].dt.to_period("W-SUN")).tail(1).reset_index(drop=True)


# ---------------------------------------------------------------- özet ve yazı

AYLAR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
UYARI = "Kesikli çizgi bugünkü fiyat. Dolarda ucuz olması alım nedeni değildir (15 Aralık testi); puana girmez."
ACIKLAMA = (
    "**Neden alım nedeni değil:** 15 Aralık 2026 testinde iyi puanlı hisseler arasında dolarda en ucuz olanlar rastgele seçimden "
    "ayrılmadı. Puanına bakmadan en ucuzları almak çok kazandırmıştı, ama kazanç çökmüş şirketlerin toparlanmasından geldi.",
    "**Dolar fiyatı:** hissenin kapanışı, aynı günün dolar/TL kuruna bölünür; her haftanın son kapanışı çizilir. Bölünme ve "
    "bedelsizler düzeltilmiştir. Temettüler dahil değildir: temettü veren hissede gerçek kazanç çizgiden yüksektir.",
    "**Geçmişine göre yeri:** bugünkü dolar fiyatından ucuz geçen haftaların payı. %20'nin altındaysa düşük, %80'in üstündeyse "
    "yüksek yazar. Üç yıldan kısa geçmişte yazılmaz.",
    "**Neyi göstermez:** şirketin kârı, borcu ve pay sayısı yıllar içinde değişir, doların kendisi de değer kaybeder. Eski bir "
    "fiyatın görülmüş olması oraya döneceği anlamına gelmez.",
)


def dolar_yaz(v: float) -> str:
    b = 0 if v >= 1000 else 1 if v >= 100 else 2 if v >= 0.1 else 3 if v >= 0.01 else 4
    return f"{v:,.{b}f}".replace(",", "X").replace(".", ",").replace("X", ".") + " $"


def _ay(t) -> str:
    return f"{AYLAR[t.month - 1]} {t.year}"


def ozet(d: pd.DataFrame) -> dict | None:
    """{simdi, tarih, bas, pay, en_az, en_cok, hafta, yargi, renk, ek}. pay: bugünden ucuz geçen haftaların oranı."""
    if d is None or len(d) < 2:
        return None
    s, son = d["dolar"], d.iloc[-1]
    az, cok = d.loc[s.idxmin()], d.loc[s.idxmax()]
    v, pay = float(son["dolar"]), float((s.iloc[:-1] < son["dolar"]).mean())
    o = {"simdi": v, "tarih": son["tarih"], "bas": d["tarih"].iloc[0], "pay": pay, "hafta": len(d),
         "en_az": (float(az["dolar"]), az["tarih"]), "en_cok": (float(cok["dolar"]), cok["tarih"])}
    uclar = []
    if cok["tarih"] != son["tarih"]:
        uclar.append(f"En yüksek {dolar_yaz(o['en_cok'][0])} ({_ay(cok['tarih'])}), bugün onun %{(1 - v / o['en_cok'][0]) * 100:.0f} altında")
    if az["tarih"] != son["tarih"]:
        uclar.append(f"{'en' if uclar else 'En'} düşük {dolar_yaz(o['en_az'][0])} ({_ay(az['tarih'])})")
    uc = "; ".join(uclar) + "."
    if len(d) < EN_AZ_HAFTA:
        return o | {"yargi": "Geçmişi kısa, yeri söylenemez.", "renk": "sonuk", "ek": f"Veri {_ay(o['bas'])} ayından beri. {uc}"}
    yer = "düşük" if pay <= ALT_PAY else "yüksek" if pay >= UST_PAY else "ortalarda"
    oran = ("bundan ucuz olduğu hafta yok" if pay == 0 else "hep bundan ucuzdu" if pay == 1 else
            f"haftaların %{min(max(round(pay * 100), 1), 99)} kadarında bundan ucuzdu")
    return o | {"yargi": f"Dolarda kendi geçmişine göre {yer}.", "renk": "", "ek": f"{oran[0].upper()}{oran[1:]}. {uc}"}
