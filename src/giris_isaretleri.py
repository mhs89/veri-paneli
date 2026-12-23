"""Hisseye giriş işaretleri ve Bugün kartındaki öneri (23.12.2026 denetimi; Mustafa "Buna göre düzenle", "Evet, ekle",
"Evet, öyle koy").

Denenmemiş bir görüştür; puan, takip listesi, kâğıt sepet ve dağılım kuralı buna bakmaz. Üç işaret, plan yazıldıktan sonra
(BASLANGIC) ilk kez sağlandığı gün "geldi" olur ve öyle kalır (o parça alınmış sayılır); koşul sonradan bozulursa
"simdi" False döner ve ekranda yazar:
  1. İlk faiz indirimi ve TCMB fonlama maliyetinin politika faizine dönmüş olması: artışın dörtte biri.
  2. İkinci faiz indirimi ve yıllık enflasyonun son açıklanan ayda düşmüş olması: dörtte biri.
  3. Reel faizin %5'in altına inmesi: kalan yarısı.
Reel faiz uygulamanın tek tanımıyla: politika faizi - bilinen son yıllık TÜFE (birlesik_test.reel_faiz). Eşik de aynı.
Alım BIST 30 fonuna; işaret gelmeden para KTV'de kalır. Bilgi amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from src.birlesik_test import ESIK_YUKSEK as ESIK

BASLANGIC = date(2026, 12, 22)   # planın yazıldığı gün; önceki indirimler (son: Ekim 2026) sayılmaz
FONLAMA_PAYI = 0.005             # fonlama maliyeti politika faizine bu kadar yakınsa "dönmüş" sayılır
PARCA = ("dörtte biri", "dörtte biri", "kalan yarısı")
OLCU = (0.25, 0.25, 0.50)
KESIR = ("1/4", "1/4", "1/2")
AD = ("İlk faiz indirimi, fonlama da politika faizinde", "İkinci indirim, enflasyon da düşüyor", "Reel faiz 5 puanın altında")
# Denetim (22.12.2026'da biten dönemler, KTV vergi sonrası; BIST 30 fonu 3 yılda ZPX30, 5 yılda HSBC BIST 30 fonu)
KIYAS = {"tarih": "22.12.2026", 3: {"KTV": 0.40, "BIST 30": 0.21}, 5: {"KTV": 0.33, "BIST 30": 0.49}}


def _gunluk(s: pd.Series | None, gunler: pd.DatetimeIndex) -> pd.Series | None:
    """Seriyi günlere taşır (son bilinen değer); veri yoksa None."""
    if s is None:
        return None
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return None
    i = pd.DatetimeIndex(s.index)
    s.index = (i.tz_localize(None) if i.tz is not None else i).normalize()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.reindex(s.index.union(gunler)).ffill().reindex(gunler)


def _yayin(tufe: pd.Series | None) -> pd.Series | None:
    """Aylık TÜFE serisinin indeksini açıklandığı güne çevirir: Kasım enflasyonu Aralık'ın 3'ünde bilinir."""
    if tufe is None:
        return None
    s = pd.to_numeric(tufe, errors="coerce").dropna().sort_index()
    s.index = pd.DatetimeIndex([pd.Timestamp(t).tz_localize(None).to_period("M").to_timestamp("M").normalize() + pd.Timedelta(days=3)
                                for t in s.index])
    return s


def hesapla(politika: pd.Series | None, fonlama: pd.Series | None, tufe: pd.Series | None, bugun: date,
            baslangic: date = BASLANGIC) -> dict:
    """politika: faiz değişiklikleri ya da günlük seri; fonlama: TCMB ağırlıklı ortalama fonlama maliyeti; tufe: aylık
    yıllık enflasyon. Hepsi ondalık (0,36). Dönüş: bugünkü değerler + 'isaretler' (3 kayıt; veri eksikse durum None)."""
    gunler = pd.date_range(baslangic, max(bugun, baslangic))
    p, f = _gunluk(politika, gunler), _gunluk(fonlama, gunler)
    yayin = _yayin(tufe)
    t = _gunluk(yayin, gunler)
    onceki = _gunluk(yayin.shift(1), gunler) if yayin is not None else None
    indirim = (p.diff() < -1e-9).cumsum() if p is not None else None
    reel = (p - t).round(6) if p is not None and t is not None else None

    kosul = [
        (indirim >= 1) & (f <= p + FONLAMA_PAYI) if p is not None and f is not None else None,
        (indirim >= 2) & (t < onceki - 1e-9) if p is not None and t is not None and onceki is not None else None,
        reel < ESIK if reel is not None else None,
    ]
    isaretler = []
    for ad, parca, k in zip(AD, PARCA, kosul):
        if k is None:
            isaretler.append({"ad": ad, "parca": parca, "geldi": None, "tarih": None, "simdi": None})
            continue
        gun = k[k].index
        isaretler.append({"ad": ad, "parca": parca, "geldi": bool(len(gun)), "tarih": gun[0].date() if len(gun) else None,
                          "simdi": bool(k.iloc[-1])})

    def son(s):
        return None if s is None or pd.isna(s.iloc[-1]) else float(s.iloc[-1])
    fs = None if fonlama is None else fonlama.dropna()
    return {"politika": son(p), "fonlama": son(f), "tufe": son(t), "tufe_onceki": son(onceki), "reel": son(reel), "esik": ESIK,
            "indirim": None if indirim is None else int(indirim.iloc[-1]),
            "fonlama_tarihi": pd.Timestamp(fs.index[-1]).date() if fs is not None and len(fs) else None,
            "tufe_ay": None if tufe is None or tufe.dropna().empty else str(pd.Timestamp(tufe.dropna().sort_index().index[-1]).to_period("M")),
            "isaretler": isaretler}


# ----------------------------------------------------------------- veri
def veri_al() -> dict:
    """Politika faizi ve TÜFE borsapy'den (TCMB, TÜİK), fonlama maliyeti haftalık EVDS dosyasından (data/faiz_evds.csv).
    Alınamayan seri None; ekranda "veri yok" yazar, "gelmedi" sayılmaz."""
    import sys

    import borsapy as bp

    from src import evds

    out: dict = {"politika": None, "fonlama": None, "tufe": None}
    try:
        g = bp.TCMB().history("policy", period="max")
        s = pd.to_numeric(g["lending" if "lending" in g else g.columns[-1]], errors="coerce").dropna() / 100
        out["politika"] = s if len(s) else None
    except Exception as e:
        print(f"[uyari] politika faizi geçmişi: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        g = bp.Inflation().tufe(start=(pd.Timestamp.today() - pd.Timedelta(days=400)).strftime("%Y-%m-%d"))
        s = pd.to_numeric(g["YearlyInflation"], errors="coerce").dropna().sort_index() / 100
        out["tufe"] = s if len(s) else None
    except Exception as e:
        print(f"[uyari] yıllık TÜFE geçmişi: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        d = evds.faiz_serileri()
        s = d["politika"].dropna() / 100 if d is not None and "politika" in d else None   # dosyada 'politika' = fonlama maliyeti
        out["fonlama"] = s if s is not None and len(s) else None
    except Exception as e:
        print(f"[uyari] fonlama maliyeti: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def oneri(h: dict | None) -> tuple[str, str]:
    """Bugün kartının başlığı ve tek cümlesi: işaretlere göre ne yapılacağı."""
    gelen = [x for x in (h or {}).get("isaretler", []) if x["geldi"]]
    if not gelen:
        return "Para KTV'de kalsın, sepeti alma", ("Sepet gerçek parayla alınmaz, yalnız kâğıt üzerinde izlenir. Hisse istersen "
                                                   "yeri ucuz bir BIST 30 fonu (Fonlar sayfasında).")
    toplam = sum(o for o, x in zip(OLCU, h["isaretler"]) if x["geldi"])
    parca = {0.25: "dörtte biri", 0.5: "yarısı", 0.75: "dörtte üçü"}.get(toplam, "tamamı")
    return (f"{len(gelen)} giriş işareti geldi", f"Planladığın hisse artışının {parca} BIST 30 fonuna geçebilir"
            + ("" if toplam >= 1 else ", kalanı KTV'de bekler") + ". Sepet yine yalnız kâğıt üzerinde izlenir.")
