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
ONCEKI_INDIRIM = date(2026, 10, 22)   # sayılmayan son indirim: %37 -> %36 (EVDS politika faizi); yalnız ekran yazısı için
FONLAMA_PAYI = 0.005             # fonlama maliyeti politika faizine bu kadar yakınsa "dönmüş" sayılır
PARCA = ("dörtte biri", "dörtte biri", "kalan yarısı")
OLCU = (0.25, 0.25, 0.50)
KULLANILAN = (("politika", "fonlama"), ("politika", "tufe"), ("politika", "tufe"))   # her işaretin baktığı sayılar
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
            baslangic: date = BASLANGIC, durum: dict | None = None) -> dict:
    """politika: faiz değişiklikleri ya da günlük seri; fonlama: TCMB ağırlıklı ortalama fonlama maliyeti; tufe: aylık
    yıllık enflasyon. Hepsi ondalık (0,36). durum: resmi_veri.durum(); o tarihten sonra yeni karar ya da veri çıkmış (eski) sayıyla
    işaret için "gelmedi" denmez. Dönüş: bugünkü değerler + 'isaretler' (3 kayıt; veri eksik ya da eskiyse geldi None)."""
    hal = {k: v["hal"] for k, v in (durum or {}).items()}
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
    for ad, parca, k, bakilan in zip(AD, PARCA, kosul, KULLANILAN):
        eski = any(hal.get(b) == "eski" for b in bakilan)
        gun = k[k].index if k is not None else []
        if k is None or (eski and not len(gun)):
            isaretler.append({"ad": ad, "parca": parca, "geldi": None, "tarih": None, "simdi": None, "eski": eski and k is not None})
            continue
        isaretler.append({"ad": ad, "parca": parca, "geldi": bool(len(gun)), "tarih": gun[0].date() if len(gun) else None,
                          "simdi": bool(k.iloc[-1])})

    def son(s):
        return None if s is None or pd.isna(s.iloc[-1]) else float(s.iloc[-1])
    fs = None if fonlama is None else fonlama.dropna()
    return {"politika": son(p), "fonlama": son(f), "tufe": son(t), "tufe_onceki": son(onceki), "reel": son(reel), "esik": ESIK,
            "indirim": None if indirim is None else int(indirim.iloc[-1]),
            "fonlama_tarihi": ((durum or {}).get("fonlama") or {}).get("tarih")
                              or (pd.Timestamp(fs.index[-1]).date() if fs is not None and len(fs) else None),
            "politika_tarihi": ((durum or {}).get("politika") or {}).get("tarih"), "durum": durum,
            "tufe_ay": None if tufe is None or tufe.dropna().empty else str(pd.Timestamp(tufe.dropna().sort_index().index[-1]).to_period("M")),
            "isaretler": isaretler}


def indirim_yazisi(n: int | None) -> str:
    """Ekrandaki indirim sayısı: sayımın nereden başladığı yazılır, Ekim 2026 indirimi yok sayılmış gibi görünmez."""
    if n is None:
        return "İndirim sayısı bilinmiyor"
    if n:
        return f"{BASLANGIC:%d.%m.%Y}'dan beri {n} indirim"
    return f"{BASLANGIC:%d.%m.%Y}'dan beri indirim yok (son indirim {ONCEKI_INDIRIM:%d.%m.%Y})"


# ----------------------------------------------------------------- veri
def veri_al(an=None) -> dict:
    """Üç seri (ondalık) ve tazelikleri (src/resmi_veri.py): kaynak susarsa son resmi sayı. Kullanılamayacak kadar eski seri None."""
    from src import resmi_veri as rv

    d = rv.durum(an)
    seri = {"politika": rv.politika, "fonlama": rv.fonlama, "tufe": lambda: rv.tufe()["YearlyInflation"].dropna().tail(14)}
    out: dict = {"durum": d}
    for k, fn in seri.items():
        s = fn() / 100 if d[k]["hal"] in ("guncel", "eski") else None
        if s is not None:
            s.attrs.clear()
        out[k] = s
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
