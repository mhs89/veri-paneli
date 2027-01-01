"""Politika faizi, enflasyon (TÜFE) ve TCMB fonlama maliyeti: kaynak susunca son resmi sayı, tarihiyle (24.12.2026, Mustafa).

www.tcmb.gov.tr yanıt vermeyince ekran "veri yok" yazıyor, daha kötüsü şirket kârları enflasyona göre düzeltilmeden puanlanıyordu.
Bu sayılar ayda en çok bir kez değişir; artık her yer buradan okur. Sıra:
  1. TCMB sayfası (borsapy)
  2. EVDS, TCMB'nin veri servisi (anahtar varsa: iş akışları)
  3. Son kayıt: data/resmi_oranlar.json (iş akışları her iş günü yeniler), yoksa config/resmi_oranlar_ilk.json
Güvenli bağlantı doğrulaması hiçbir yerde kapatılmaz.
Eski sayı güncel gibi geçmez (`durum`): o tarihten sonra faiz kararı çıktıysa ya da yeni ayın enflasyonu açıklandıysa "eski" olur ve
ekranda yazar; iki karar ya da iki ay geride kaldıysa kullanılmaz. Kural, eşik, puan değişmez.

    python -m src.resmi_veri     kaydı yeniler; enflasyon düzeltmesine yetecek TÜFE yoksa 1 döner (iş akışı durur, eski puanlar kalır)
"""
from __future__ import annotations

import json
import sys
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "data" / "resmi_oranlar.json"
ILK = KOK / "config" / "resmi_oranlar_ilk.json"
TR = timezone(timedelta(hours=3))
TABLO, EVDS, KAYIT = "TCMB", "EVDS", "son kayıt"
BAS_TUFE = "2005-01-01"
KIYAS_SINIRI = 0.02          # iki kaynak aynı ayda puan olarak bundan çok ayrılırsa kayıt yenilenmez
FONLAMA_GUN = 10             # fonlama maliyeti günlük yayımlanır; son gözlem bundan eskiyse "eski"
BEKLE, TUT = 600, 6 * 3600   # yanıt vermeyen kaynak 10 dakika yeniden denenmez; gelen sayı 6 saat saklanır
HAL = ("guncel", "eski", "kullanilmaz")
_BELLEK: dict = {}


def simdi() -> datetime:
    return datetime.now(TR)


# ----------------------------------------------------------------- EVDS
def _aylik(df: pd.DataFrame | None) -> pd.Series | None:
    if df is None or df["tufe"].dropna().empty:
        return None
    s = df["tufe"].dropna()
    s.index = pd.DatetimeIndex(s.index).to_period("M")
    s = s.groupby(level=0).last()
    return s.reindex(pd.period_range(s.index[0], s.index[-1], freq="M"))


def evds_tufe(baslangic: str = BAS_TUFE, indir=None) -> pd.DataFrame | None:
    """EVDS endekslerinden aylık ve yıllık TÜFE (%), TCMB tablosunun biçiminde (ay başı, iki hane). Ortada ay eksikse None.

    Eski (2003=100) serinin sayıları büyük olduğu için iki haneli endeksten çıkan oran daha kesin: varsa o kullanılır."""
    from src import evds

    ilk = pd.Timestamp(baslangic).to_period("M")
    bas = f"{(ilk - 13).to_timestamp():01-%m-%Y}"
    kodlar = (evds.MAKRO_ARSIV["tufe"], evds.MAKRO["tufe"][0])
    parca = [_aylik(evds.cek({"tufe": k}, bas=bas, indir=indir, ek="&frequency=5&aggregationTypes=avg")) for k in kodlar]
    parca = [p for p in parca if p is not None]
    if not parca:
        return None

    def oran(n):
        d = None
        for s in parca:
            r = (s.pct_change(n, fill_method=None) * 100).round(2)
            d = r if d is None else d.combine_first(r)
        return d[d.index >= ilk]
    df = pd.DataFrame({"MonthlyInflation": oran(1), "YearlyInflation": oran(12)})
    if df.empty or df.index[0] != ilk or df.isna().any().any() or len(df) != (df.index[-1] - ilk).n + 1:
        print("[uyari] EVDS TÜFE'sinde eksik ay var, kullanılmadı", file=sys.stderr)
        return None
    df.index = df.index.to_timestamp()
    return df


def _gunluk(kod: str, bas: str, indir=None) -> pd.Series | None:
    from src import evds

    df = evds.cek({"x": kod}, bas=bas, indir=indir)
    s = None if df is None else df["x"].dropna().sort_index()
    return s if s is not None and len(s) else None


def evds_politika(indir=None) -> pd.Series | None:
    """1 hafta vadeli repo faizi (%), günlük gözlem."""
    from src import evds

    return _gunluk(evds.POLITIKA_YEDEK, "01-01-2010", indir)


def evds_fonlama(indir=None) -> pd.Series | None:
    """TCMB ağırlıklı ortalama fonlama maliyeti (%), günlük gözlem (gerçek gün tarihiyle)."""
    from src import evds

    return _gunluk(evds.SERILER["politika"], (pd.Timestamp.today() - pd.Timedelta(days=900)).strftime("%d-%m-%Y"), indir)


# ----------------------------------------------------------------- TCMB sayfası
def _duz(i) -> pd.DatetimeIndex:
    i = pd.DatetimeIndex(pd.to_datetime(i))
    return (i.tz_localize(None) if i.tz is not None else i).normalize()


def tablo_tufe() -> pd.DataFrame:
    import borsapy as bp

    t = bp.Inflation().tufe(start=BAS_TUFE)
    t = pd.DataFrame({k: pd.to_numeric(t[k], errors="coerce").to_numpy() if k in t else float("nan")
                      for k in ("MonthlyInflation", "YearlyInflation")}, index=_duz(t.index).to_period("M").to_timestamp())
    t = t.dropna(how="all").sort_index()
    if t.empty:
        raise ValueError("boş tablo")
    return t


def tablo_politika() -> pd.Series:
    import borsapy as bp

    f = bp.TCMB().history("policy", period="max")
    sut = [c for c in f.columns if "lend" in c.lower() or "borç" in c.lower() or "rate" in c.lower()] or list(f.columns)
    s = pd.Series(pd.to_numeric(f[sut[0]], errors="coerce").to_numpy(), index=_duz(f.index)).dropna().sort_index()
    if s.empty:
        raise ValueError("boş tablo")
    return s


# ----------------------------------------------------------------- kayıt
def _oku(yol: Path) -> dict:
    try:
        d = json.loads(yol.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def kayit() -> dict:
    """Son kayıt: her sayı için iş akışının dosyası ile kodla gelen ilk kayıttan yenisi."""
    a, b = _oku(DOSYA), _oku(ILK)
    out = {}
    for k in ("tufe", "politika", "fonlama"):
        x = [d[k] for d in (a, b) if d.get(k) and d[k].get("gozlem")]
        if x:
            out[k] = max(x, key=lambda v: str(v["gozlem"]))
    return out


def _kayit_tufe() -> pd.DataFrame | None:
    k = kayit().get("tufe")
    if not k:
        return None
    df = pd.DataFrame.from_dict(k["aylar"], orient="index", columns=["MonthlyInflation", "YearlyInflation"]).astype(float)
    df.index = pd.to_datetime(df.index + "-01")
    return df.sort_index()


def _kayit_seri(ad: str) -> tuple[pd.Series, date] | None:
    k = kayit().get(ad)
    if not k:
        return None
    s = pd.Series({pd.Timestamp(t): float(v) for t, v in k["seri"]}).sort_index()
    return s, date.fromisoformat(str(k["gozlem"]))


# ----------------------------------------------------------------- okuma
def _anahtarla(fn):
    from src import evds

    return lambda: fn() if evds.anahtar() else None


def _gozlemli(fn):
    def al():
        s = fn()
        return None if s is None else (degisimler(s), s.index[-1].date())
    return al


def degisimler(s: pd.Series) -> pd.Series:
    """Günlük seriden yalnız değerin değiştiği günler."""
    s = s.dropna().sort_index()
    return s[s.diff().abs().fillna(1) > 1e-9]


def _sirayla(ad: str, kaynaklar: list[tuple]):
    """İlk yanıt veren kaynak: (kaynak adı, veri). Kayıt dosyası her seferinde okunur, ağ kaynakları bellekte tutulur."""
    import borsapy as bp

    for kaynak, fn in kaynaklar:
        # Anahtarda borsapy sınıfları da var: sahte kaynak kullanan test başka testin sonucunu görmez
        a, t = (ad, kaynak, getattr(bp, "Inflation", None), getattr(bp, "TCMB", None)), time.time()
        eski = _BELLEK.get(a) if kaynak != KAYIT else None
        if eski and t - eski[0] < (BEKLE if eski[1] is None else TUT):
            v = eski[1]
        else:
            try:
                v = fn()
            except Exception as e:
                print(f"[uyari] {ad} ({kaynak}): {type(e).__name__}", file=sys.stderr)
                v = None
            _BELLEK[a] = (t, v)
        if v is not None:
            return kaynak, v
    return None, None


def tufe(baslangic: str | None = None) -> pd.DataFrame | None:
    """Aylık ve yıllık TÜFE (%), eskiden yeniye, ay başı tarihli; attrs['kaynak']. Hiçbir yerde yoksa None."""
    kaynak, df = _sirayla("TÜFE", [(TABLO, tablo_tufe), (EVDS, _anahtarla(evds_tufe)), (KAYIT, _kayit_tufe)])
    if df is None:
        return None
    k = _kayit_tufe() if kaynak != KAYIT else None
    if k is not None and k.index[-1] > df.index[-1]:   # canlı kaynak elimizdekinden geride kalmış
        kaynak, df = KAYIT, k
    df = df[df.index >= pd.Timestamp(baslangic).replace(day=1)].copy() if baslangic else df.copy()
    df.attrs["kaynak"] = kaynak
    return df


def politika() -> pd.Series | None:
    """Politika faizi (%), değiştiği günler; attrs: kaynak, gozlem (sayının geçerli olduğu bilinen son gün)."""
    kaynak, v = _sirayla("politika faizi", [(TABLO, lambda: (tablo_politika(), None)), (EVDS, _anahtarla(_gozlemli(evds_politika))),
                                            (KAYIT, lambda: _kayit_seri("politika"))])
    if v is None:
        return None
    s = v[0].copy()
    s.attrs.update(kaynak=kaynak, gozlem=v[1] or simdi().date())
    return s


def fonlama() -> pd.Series | None:
    """Fonlama maliyeti (%), değiştiği günler; attrs: kaynak, gozlem (son gözlem günü). Yalnız EVDS yayımlar."""
    kaynak, v = _sirayla("fonlama maliyeti", [(EVDS, _anahtarla(_gozlemli(evds_fonlama))), (KAYIT, lambda: _kayit_seri("fonlama"))])
    if v is None:
        return None
    s = v[0].copy()
    s.attrs.update(kaynak=kaynak, gozlem=v[1])
    return s


@contextmanager
def yerine_gec():
    """İçeride bp.Inflation().tufe buradan okur. toplam_getiri.uzun_veri_toplam eski testlerin de ortak kodu olduğu için
    değiştirilmedi; yalnız ileri kaydın veri çekimi sürerken kullanılır."""
    import borsapy as bp

    asil, hazir = bp.Inflation, tufe()

    class Kayitli:
        def tufe(self, start: str, **k):
            if hazir is None:
                raise ValueError("enflasyon verisi yok")
            return hazir[hazir.index >= pd.Timestamp(start)].copy()
    bp.Inflation = Kayitli
    try:
        yield None if hazir is None else {"kaynak": hazir.attrs["kaynak"], "son_ay": f"{hazir.index[-1]:%Y-%m}"}
    finally:
        bp.Inflation = asil


def kiyasla() -> dict | None:
    """TCMB tablosu ile EVDS'nin aynı ayları (2005'ten): {ay, fark, son}. Biri yanıt vermezse None."""
    from src import evds

    t, e = _dene(tablo_tufe), _dene(evds_tufe) if evds.anahtar() else None
    if t is None or e is None:
        return None
    n, f = _fark(t, e)
    return {"ay": n, "fark": f, "son": (f"{t.index[-1]:%Y-%m}", f"{e.index[-1]:%Y-%m}")}


# ----------------------------------------------------------------- tazelik
def beklenen_tufe_ayi(an: datetime) -> str:
    """an itibarıyla açıklanmış olması gereken son ay ('2026-11'); TÜİK sabah 10.00'da açıklar."""
    from src import dengeleme_kosulu as dk

    ay = dk.beklenen_ay(an.date())
    gun = dk.aciklama_gunu(ay)
    if an.date() > gun or (an.date() == gun and an.hour >= 10):
        return ay
    return str(pd.Period(ay, "M") - 1)


def _kacan_karar(gozlem: date, an: datetime) -> list[date]:
    """gozlem gününden sonraki, açıklanmış faiz kararları (14.00'te çıkar; EVDS karar gününe yeni faizi yazar)."""
    from src import beklenti_takvimi as bt

    return [d for d in bt.ppk_takvimi().get("kararlar") or []
            if gozlem < d and (d < an.date() or (d == an.date() and an.hour >= 14))]


def durum(an: datetime | None = None) -> dict:
    """Ekranların okuduğu özet: {'politika' | 'tufe' | 'fonlama': {deger (%), tarih, kaynak, hal, not}}.
    hal: guncel; eski (gösterilir, eski olduğu yazar); kullanilmaz (iki karar ya da iki ay geride); yok."""
    from src import dengeleme_kosulu as dk

    an = an or simdi()
    out = {k: {"deger": None, "tarih": None, "kaynak": None, "hal": "yok", "not": ""} for k in ("politika", "tufe", "fonlama")}
    p = politika()
    if p is not None:
        g = p.attrs["gozlem"]
        kacan = _kacan_karar(g, an)
        out["politika"] = {"deger": float(p.iloc[-1]), "tarih": g, "kaynak": p.attrs["kaynak"], "hal": HAL[min(len(kacan), 2)],
                           "not": f"{kacan[-1]:%d.%m.%Y} faiz kararı bu sayıda yok" if kacan else ""}
    t = tufe()
    y = t["YearlyInflation"].dropna() if t is not None else []
    if len(y):
        ay, bek = str(y.index[-1].to_period("M")), beklenen_tufe_ayi(an)
        geri = max((pd.Period(bek, "M") - pd.Period(ay, "M")).n, 0)
        out["tufe"] = {"deger": float(y.iloc[-1]), "tarih": ay, "kaynak": t.attrs["kaynak"], "hal": HAL[min(geri, 2)],
                       "not": f"{dk.ay_yaz(bek)} enflasyonu açıklandı, bu sayı {dk.ay_yaz(ay)} ayının" if geri else ""}
    f = fonlama()
    if f is not None:
        g = f.attrs["gozlem"]
        eski = (an.date() - g).days > FONLAMA_GUN
        out["fonlama"] = {"deger": float(f.iloc[-1]), "tarih": g, "kaynak": f.attrs["kaynak"], "hal": HAL[int(eski)],
                          "not": f"fonlama maliyeti {g:%d.%m.%Y} gününün" if eski else ""}
    return out


def ekran_notu(d: dict | None = None) -> tuple[str, bool]:
    """Faiz ve enflasyonun altına yazılan (kısa not, uyarı mı). İkisi de canlı kaynaktan ve güncelse boş."""
    d = d or durum()
    ad = {"politika": "politika faizi", "tufe": "enflasyon"}
    yok = [v for k, v in ad.items() if d[k]["hal"] in ("yok", "kullanilmaz")]
    eski = [d[k]["not"] for k in ad if d[k]["hal"] == "eski"]
    if yok:
        return f"Elde yeterince yeni {' ve '.join(yok)} yok; eski sayıyla hesap yapılmıyor.", True
    if eski:
        return f"Eski sayı: {'; '.join(eski)}. Yenisi alınınca değişir.", True
    if any(d[k]["kaynak"] == KAYIT for k in ad):
        return "Merkez Bankası'nın sitesi şu an okunamıyor; bunlar son resmi sayılar, sonrasında yeni karar ya da veri açıklanmadı.", False
    return "", False


# ----------------------------------------------------------------- yenileme (iş akışları)
def _fark(a: pd.DataFrame, b: pd.DataFrame) -> tuple[int, float]:
    o = a.index.intersection(b.index)
    return len(o), round(float((a.loc[o] - b.loc[o]).abs().max().max()), 4) if len(o) else 0.0


def _dene(fn):
    try:
        return fn()
    except Exception as e:
        print(f"[uyari] {getattr(fn, '__name__', 'kaynak')}: {type(e).__name__}", file=sys.stderr)
        return None


def guncelle(an: datetime | None = None) -> list[str]:
    """Kaydı canlı kaynaklardan yeniler; dönüş özet satırları. Kaynak yanıt vermezse ya da sayılar tutmazsa eski kayıt kalır."""
    from src import evds

    an = an or simdi()
    yeni, sat, damga = kayit(), [], an.isoformat(timespec="minutes")
    e = _dene(evds_tufe) if evds.anahtar() else None
    t = _dene(tablo_tufe)
    if t is not None and t.isna().any().any():
        t = None
    s, kaynak = (t, TABLO) if t is not None else (e, EVDS)
    if t is not None and e is not None:
        n, f = _fark(t, e)
        sat.append(f"TÜFE iki kaynakta {n} ay, en büyük fark {f:.2f} puan.")
        if f > KIYAS_SINIRI:
            s = None
            sat.append("TÜFE kaydı yenilenmedi: iki kaynak tutmuyor.")
        elif e.index[-1] > t.index[-1]:
            s, kaynak = e, EVDS
    eski = _kayit_tufe()
    if s is not None and eski is not None:
        n, f = _fark(s, eski)
        if f > KIYAS_SINIRI or s.index[-1] < eski.index[-1] or s.index[0] > eski.index[0]:
            s = None
            sat.append(f"TÜFE kaydı yenilenmedi: eski kayıtla tutmuyor ya da daha kısa ({n} ay, fark {f:.2f}).")
    if s is not None:
        yeni["tufe"] = {"gozlem": f"{s.index[-1]:%Y-%m}", "kaynak": kaynak, "alindi": damga,
                        "aylar": {f"{i:%Y-%m}": [round(float(a), 2), round(float(b), 2)]
                                  for i, a, b in zip(s.index, s["MonthlyInflation"], s["YearlyInflation"])}}
    for ad, fn in (("politika", evds_politika), ("fonlama", evds_fonlama)):
        g = _dene(fn) if evds.anahtar() else None
        if g is not None and str(g.index[-1].date()) >= str((yeni.get(ad) or {}).get("gozlem", "")):
            yeni[ad] = {"gozlem": str(g.index[-1].date()), "kaynak": EVDS, "alindi": damga,
                        "seri": [[f"{i:%Y-%m-%d}", round(float(v), 4)] for i, v in degisimler(g).items()]}
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(yeni, ensure_ascii=False), encoding="utf-8")
    _BELLEK.clear()
    for ad, v in durum(an).items():
        sayi = "yok" if v["deger"] is None else f"%{v['deger']:.2f}".replace(".", ",")
        sat.append(f"{ad}: {sayi} ({v['tarih']}, {v['kaynak']}, {v['hal']})" + (f"; {v['not']}" if v["not"] else ""))
    return sat


def duzeltme_hazir(an: datetime | None = None) -> bool:
    """Şirket kârlarının enflasyon düzeltmesi (TMS 29) için TÜFE yeterli mi: 2015'ten beri eksiksiz ve en çok bir ay geride."""
    t = tufe("2015-01-01")
    if t is None or t.empty or t.index[0] != pd.Timestamp("2015-01-01") or t["MonthlyInflation"].isna().any():
        return False
    if len(t) != (t.index[-1].to_period("M") - pd.Period("2015-01", "M")).n + 1:
        return False
    return durum(an)["tufe"]["hal"] in ("guncel", "eski")


def main() -> int:
    for s in guncelle():
        print(s)
    if not duzeltme_hazir():
        print("[hata] yeterli enflasyon verisi yok: şirket kârları düzeltilemez, puan ve oranlar yenilenmedi, eskileri geçerli")
        return 1
    print("Enflasyon düzeltmesi hazır.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
