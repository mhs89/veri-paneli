"""Değer + tutma + kâr alma yöntemi ("Kuzey Borsa yöntemi") geçmiş testi (10 Ara 2026, kullanıcı isteği).

Soru: "Şirketi değerle, adil değerinin altındayken al; gidişat ve bilanço iyi oldukça tut; bilanço bozulunca ya da
fiyat adil değerin çok üstüne çıkıp trend zayıflayınca kârı al" yöntemi, o gün bilinen verilerle uygulansaydı
6-12 ayda enflasyonu ve BIST 100/50/30'u yener miydi, ve aynı zamanlarda rastgele seçilen hisselerden iyi olur muydu?
Ayrıca: iyi sonuç doğru SEKTÖRDEN mi, sektör içinde doğru HİSSEDEN mi geliyor?

Kullanıcının anlattığı örnekler (ASTOR: pahalıyken almadı, ucuzlayınca aldı, adil değerin ~%100 üstünde ve bilanço
beğenilmeyince 6-8 ay sonra sattı) kurala aşağıdaki gibi çevrildi. Sabitler sonuçlara bakılmadan önce yazıldı
(config/on_kayit.yaml, kuzey_testi, 10.12.2026); sonuçtan sonra değiştirilmez.

KONTROL: her ayın 15'i (o gün bilinen fiyat ve açıklanmış son bilanço), işlem ertesi işlem günü açılışta.
ADİL DEĞER: src/adil_deger.py (emsal F/K, PD/DD, FD/FAVÖK, FD/Satış + kendi PD/DD ve FD/FAVÖK geçmişi; medyan).
ALIM (hepsi birden):
  1. Adil değerin en az %20 altında (potansiyel >= +%20, en az 2 model)
  2. Son 12 ay net kâr > 0
  3. Son 12 ay faaliyet kârı reel olarak büyüyor (bir yıl öncesine göre, TÜFE ile düzeltilmiş, >= 0)
  4. Net borç / FAVÖK < 3 (FAVÖK pozitif olmalı)
  Boş yer varsa adaylar potansiyele göre sıralanır; portföy en çok 10 hisse, her biri girişte eşit pay (1/10).
  Boş yer katılım fonunda (KTV) bekler.
ÇIKIŞ:
  a. Temel bozulma (hemen): son 12 ay net kâr <= 0 VEYA (reel net kâr VE reel faaliyet kârı ikisi birden düşüyor)
  b. Aşırı pahalılık: fiyat adil değerin en az 2 katı (modellerin medyanı, alt eleme yok, en az 2 model)
     - Ana kural (K1): yalnızca trend de bozulduysa (kapanış 200 günlük ortalamanın altında). Trend sürüyorsa tut.
     - K2: trende bakmadan sat.
  K3 (kıyas): aynı alım kuralı, kural çıkışı yok, her hisse 12 ay tutulur (çıkış kurallarının katkısını ölçer).
Stop-loss yok (kullanıcı kararı).

ŞANS KONTROLÜ (aynı işlem takvimiyle rastgele seçim, 500 deneme):
  R1: her alımda, o gün değerlenebilen likit evrenden rastgele bir hisse alınır ve aynı gün satılır.
  R2: aynı, ama rastgele hisse stratejinin aldığı hissenin SEKTÖRÜNDEN seçilir.
  Strateji R1'i geçiyorsa yöntem şanstan ayrışıyor. R2 de R1'i geçiyorsa sektör seçimi işe yarıyor; strateji
  R2'yi de geçiyorsa sektör içinde hisse seçimi işe yarıyor. Ölçüt: %90 (src/dogruluk.py).
  Deflated Sharpe: 6 aylık çakışmayan dönemlerde TÜFE üstü getiri, %95.

DÖNEM: 2019-04-15 - 2025-12-31 (geliştirme). 2026 kilitli (KILIDI_AC=kuzey_testi). Veri 2017'den (mali arşiv).

    python -m src.kuzey_testi   -> raporlar/kuzey_testi_<tarih>.md
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import adil_deger as ad
from src import temel_test as tt

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "kuzey_testi"
BASLANGIC = pd.Timestamp("2019-04-15")
GELISTIRME_BITIS = pd.Timestamp("2025-12-31")
KONTROL_GUNU = 15
MAKS_POZISYON = 10
ALIM_POTANSIYEL = 0.20
BORC_SINIRI = 3.0
PAHALI_KAT = 2.0          # fiyat >= 2 × adil değer
TREND_GUN = 200
ALIM_LIKIT = 100          # alım: o günün en likit 100 hissesi
IZLEME_LIKIT = 110        # eldeki hisse likit 100'den biraz düşse de izlenmeye devam eder
SABIT_TUTMA_AY = 12
RASTGELE_ADET = 500
TOHUM = 11

VARYANTLAR = {
    "K1": "Ana kural: bilanço bozulunca sat; adil değerin 2 katına çıkınca trend de bozulduysa sat",
    "K2": "Bilanço bozulunca sat; adil değerin 2 katına çıkınca hemen sat",
    "K3": "Aynı alım, kural çıkışı yok: 12 ay tut",
}


# ----------------------------------------------------------------- hisse başına ölçüler (o gün bilinenle)
def reel_buyume(v: dict, kalem: str, y: int, c: int) -> float | None:
    """Son 12 ay tutarının bir yıl öncesine göre TÜFE'den arındırılmış değişimi. TÜFE yoksa None."""
    from src import tms29

    a, (y0, c0) = tt.ttm(v, kalem, y, c), tt.onceki(y, c, 4)
    b = tt.ttm(v, kalem, y0, c0)
    k = tms29.carpan((y, c), (y0, c0))
    if a is None or b is None or k is None:
        return None
    b = b * k
    if b <= 0:
        return 1.0 if a > 0 and b < 0 else None   # zarardan kâra: büyüme sayılır
    return a / b - 1


def pahalilik(satir: pd.Series) -> float | None:
    """Fiyatın adil değere göre durumu, alt eleme olmadan (aşırı pahalıyı da görebilmek için).
    Dönüş: modellerin potansiyel medyanı (−0.5 = fiyat adil değerin 2 katı). En az 2 model."""
    m = pd.to_numeric(pd.Series([satir.get(k) for k in ad.MODELLER]), errors="coerce").dropna()
    m = m[m <= ad.UC_UST]
    return float(m.median()) if len(m) >= ad.MODEL_MIN else None


def isaretle(df: pd.DataFrame) -> pd.DataFrame:
    """Kesite alım/çıkış işaretleri: al, bozulma, pahali. df: adil_deger_hesapla çıktısı + reel büyümeler."""
    df = df.copy()
    n = lambda s: pd.to_numeric(df.get(s), errors="coerce") if s in df else pd.Series(np.nan, index=df.index)
    df["pahalilik"] = [pahalilik(r) for _, r in df.iterrows()]
    net, nbf = n("net_ttm"), n("net_borc_favok")
    rf, rn = n("reel_faaliyet"), n("reel_net")
    likit = df["likit"].astype(bool) if "likit" in df else pd.Series(True, index=df.index)
    df["al"] = likit & ((n("potansiyel") >= ALIM_POTANSIYEL) & (net > 0) & (rf >= 0) & (nbf < BORC_SINIRI)).fillna(False)
    df["bozulma"] = ((net <= 0) | ((rn < 0) & (rf < 0))).fillna(False)
    df["pahali"] = (n("pahalilik") <= 1 / PAHALI_KAT - 1).fillna(False)
    return df


# ----------------------------------------------------------------- simülasyon
@dataclass
class Islem:
    kod: str
    giris: pd.Timestamp          # karar günü (alım ertesi işlem günü açılışta)
    cikis: pd.Timestamp | None   # karar günü (satış ertesi açılışta); None = dönem sonunda hâlâ elde
    neden: str = ""
    getiri: float | None = None
    sektor: str = ""


@dataclass
class Sonuc:
    deger: pd.Series                       # ay sonu (kontrol günü) portföy değeri, 1'den başlar
    islemler: list[Islem] = field(default_factory=list)


def _sonraki_acilis(g: pd.DataFrame, t: pd.Timestamp) -> float | None:
    s = g[g.index > t]
    if s.empty:
        return None
    o = s["Open"].iloc[0] if "Open" in s and pd.notna(s["Open"].iloc[0]) and s["Open"].iloc[0] > 0 else s["Close"].iloc[0]
    return float(o)


def _kapanis(g: pd.DataFrame, t: pd.Timestamp) -> float | None:
    k = g["Close"][g.index <= t]
    return float(k.iloc[-1]) if len(k) else None


class Fiyat:
    """Hızlı fiyat erişimi (önbellekli)."""

    def __init__(self, gunluk: dict):
        self.g = gunluk
        self._a: dict = {}
        self._k: dict = {}

    def acilis(self, kod, t):
        a = (kod, t)
        if a not in self._a:
            g = self.g.get(kod)
            self._a[a] = _sonraki_acilis(g, t) if g is not None else None
        return self._a[a]

    def kapanis(self, kod, t):
        a = (kod, t)
        if a not in self._k:
            g = self.g.get(kod)
            self._k[a] = _kapanis(g, t) if g is not None else None
        return self._k[a]

    def cikti_mi(self, kod, t) -> bool:
        """Hisse t'ye kadar borsadan çıktı mı (son işlemi t'den 30 günden eski ve ayrılış işaretli)?"""
        g = self.g.get(kod)
        return bool(g is not None and g.attrs.get("borsadan_cikti") and g.index[-1] < t - pd.Timedelta(days=30))


def _nakit_carpan(nakit: pd.Series | None, a: pd.Timestamp, b: pd.Timestamp) -> float:
    if nakit is None or nakit.empty:
        return 1.0
    s = nakit.dropna()
    x, y = s[s.index <= a], s[s.index <= b]
    return float(y.iloc[-1] / x.iloc[-1]) if len(x) and len(y) else 1.0


def kontrol_tarihleri(bas: pd.Timestamp, bit: pd.Timestamp) -> list[pd.Timestamp]:
    t, liste = pd.Timestamp(bas.year, bas.month, KONTROL_GUNU), []
    while t <= bit:
        if t >= bas:
            liste.append(t)
        t = t + pd.DateOffset(months=1)
    return liste


def _tm(temettu, kod, a, b) -> float:
    """Temettü çarpanı: a'dan (hariç) b'ye (dahil) elde tutulan hissenin aldığı net temettü (toplam getiri için;
    src/adil_test.py verir). temettu None ise 1 (eski fiyat getirisi davranışı)."""
    return float(temettu(kod, a, b)) if temettu is not None else 1.0


def _yer_deger(f: Fiyat, kod, giris_t, t, giris_fiyat):
    """Elde tutulan hissenin t kapanışındaki değer çarpanı (giriş fiyatına göre)."""
    k = f.kapanis(kod, t)
    if k is None or not giris_fiyat:
        return 1.0
    return k / giris_fiyat


def simule(kesitler: dict[pd.Timestamp, pd.DataFrame], gunluk: dict, varyant: str, bitis: pd.Timestamp,
           nakit: pd.Series | None = None, sektor: pd.Series | None = None, temettu=None) -> Sonuc:
    """kesitler: kontrol günü -> isaretle() çıktısı (index hisse; al, bozulma, pahali, potansiyel, ort_ustu).
    Her yer (slot) ayrı izlenir: girişte portföyün 1/10'u, sonra kendi başına büyür (yeniden dengeleme yok)."""
    from src import evren_gecmisi as eg

    f = Fiyat(gunluk)
    tarihler = sorted(t for t in kesitler if t <= bitis)
    yer = [1.0] * MAKS_POZISYON                     # her yerin son kontrol günündeki değeri
    elde: list[dict | None] = [None] * MAKS_POZISYON  # {kod, giris_t, giris_fiyat, deger0, islem}
    islemler: list[Islem] = []
    degerler = {}
    onceki_t = None
    for t in tarihler:
        df = kesitler[t]
        # 1) değerleme: önceki kontrol gününden bugüne
        for i in range(MAKS_POZISYON):
            p = elde[i]
            if p is None:
                if onceki_t is not None:
                    yer[i] *= _nakit_carpan(nakit, onceki_t, t)
                continue
            if f.cikti_mi(p["kod"], t):          # elde tutulurken borsadan çıktı
                son = float(gunluk[p["kod"]]["Close"].iloc[-1])
                yer[i] = (p["deger0"] * son / p["giris_fiyat"] * (1 + eg.AYRILIS_GETIRISI)
                          * _tm(temettu, p["kod"], p["giris_t"], t))
                p["islem"].cikis, p["islem"].neden = t, "borsadan çıktı"
                p["islem"].getiri = yer[i] / p["deger0"] - 1
                elde[i] = None
                continue
            yer[i] = p["deger0"] * _yer_deger(f, p["kod"], p["giris_t"], t, p["giris_fiyat"]) * _tm(
                temettu, p["kod"], p["giris_t"], t)
        # 2) çıkışlar (ertesi açılışta)
        for i in range(MAKS_POZISYON):
            p = elde[i]
            if p is None:
                continue
            kod, neden = p["kod"], ""
            s = df.loc[kod] if kod in df.index else None
            if varyant == "K3":
                if t >= p["giris_t"] + pd.DateOffset(months=SABIT_TUTMA_AY):
                    neden = "12 ay doldu"
            elif s is not None:
                if bool(s.get("bozulma")):
                    neden = "bilanço bozuldu"
                elif bool(s.get("pahali")) and (varyant == "K2" or not bool(s.get("ort_ustu", True))):
                    neden = "adil değerin 2 katı" + ("" if varyant == "K2" else " + trend bozuldu")
            if not neden:
                continue
            a = f.acilis(kod, t)
            if a is None:
                continue
            tm = _tm(temettu, kod, p["giris_t"], t)
            p["islem"].cikis, p["islem"].neden = t, neden
            p["islem"].getiri = a / p["giris_fiyat"] * tm - 1
            yer[i] = p["deger0"] * a / p["giris_fiyat"] * tm
            elde[i] = None
        # 3) alımlar
        bos = [i for i in range(MAKS_POZISYON) if elde[i] is None]
        if bos and "al" in df:
            eldekiler = {p["kod"] for p in elde if p}
            aday = df[df["al"].astype(bool) & ~df.index.isin(list(eldekiler))]
            aday = aday.sort_values("potansiyel", ascending=False)
            for kod in aday.index:
                if not bos:
                    break
                a = f.acilis(kod, t)
                if a is None:
                    continue
                i = bos.pop(0)
                isl = Islem(kod, t, None, sektor=str(sektor.get(kod, "")) if sektor is not None else "")
                islemler.append(isl)
                elde[i] = {"kod": kod, "giris_t": t, "giris_fiyat": a, "deger0": yer[i], "islem": isl}
        degerler[t] = float(np.mean(yer))
        onceki_t = t
    # dönem sonu: elde kalanlar son kapanışla değerlenir
    for p in elde:
        if p is not None:
            k = f.kapanis(p["kod"], bitis)
            p["islem"].getiri = (k / p["giris_fiyat"] * _tm(temettu, p["kod"], p["giris_t"], bitis) - 1) if k else None
            p["islem"].neden = "dönem sonunda elde"
    return Sonuc(pd.Series(degerler, dtype=float), islemler)


# ----------------------------------------------------------------- rastgele kıyas (aynı işlem takvimi)
def havuzlar(kesitler: dict[pd.Timestamp, pd.DataFrame]) -> dict[pd.Timestamp, list[str]]:
    """Her kontrol günü: adil değeri hesaplanabilen likit hisseler (stratejinin seçebileceği evren)."""
    out = {}
    for t, df in kesitler.items():
        ok = pd.to_numeric(df["potansiyel"], errors="coerce").notna()
        if "likit" in df:
            ok &= df["likit"].astype(bool)
        out[t] = list(df.index[ok])
    return out


def rastgele_yol(islemler: list[Islem], kesit_tarihleri: list[pd.Timestamp], havuz: dict, gunluk: dict,
                 bitis: pd.Timestamp, rng: np.random.Generator, nakit: pd.Series | None = None,
                 sektor: pd.Series | None = None, f: Fiyat | None = None, temettu=None,
                 yer_sayisi: int = MAKS_POZISYON) -> pd.Series:
    """Stratejinin her işlemi aynı giriş/çıkış günlerinde rastgele bir hisseyle değiştirilir; portföy değeri döner.
    sektor verilirse rastgele hisse, stratejinin aldığı hissenin sektöründen seçilir (yeterli aday yoksa tüm havuz)."""
    from src import evren_gecmisi as eg

    f = f or Fiyat(gunluk)
    tarihler = sorted(t for t in kesit_tarihleri if t <= bitis)
    girisler: dict[pd.Timestamp, list[Islem]] = {}
    for isl in islemler:
        girisler.setdefault(isl.giris, []).append(isl)
    yer = [1.0] * yer_sayisi
    elde: list[dict | None] = [None] * yer_sayisi
    degerler, onceki_t = {}, None
    for t in tarihler:
        for i in range(yer_sayisi):
            p = elde[i]
            if p is None:
                if onceki_t is not None:
                    yer[i] *= _nakit_carpan(nakit, onceki_t, t)
                continue
            if f.cikti_mi(p["kod"], t):
                son = float(gunluk[p["kod"]]["Close"].iloc[-1])
                yer[i] = (p["deger0"] * son / p["giris_fiyat"] * (1 + eg.AYRILIS_GETIRISI)
                          * _tm(temettu, p["kod"], p["giris_t"], t))
                elde[i] = None
                continue
            tm = _tm(temettu, p["kod"], p["giris_t"], t)
            yer[i] = p["deger0"] * _yer_deger(f, p["kod"], p["giris_t"], t, p["giris_fiyat"]) * tm
            if p["cikis"] is not None and p["cikis"] == t:
                a = f.acilis(p["kod"], t)
                if a is not None:
                    yer[i] = p["deger0"] * a / p["giris_fiyat"] * tm
                    elde[i] = None
        for isl in girisler.get(t, []):
            bos = [i for i in range(yer_sayisi) if elde[i] is None]
            if not bos:
                break
            eldekiler = {p["kod"] for p in elde if p}
            secenek = [k for k in havuz.get(t, []) if k not in eldekiler and f.acilis(k, t) is not None]
            if sektor is not None and isl.sektor:
                ayni = [k for k in secenek if str(sektor.get(k, "")) == isl.sektor]
                if len(ayni) >= 2:
                    secenek = ayni
            if not secenek:
                continue
            kod = secenek[int(rng.integers(len(secenek)))]
            i = bos[0]
            elde[i] = {"kod": kod, "giris_t": t, "giris_fiyat": f.acilis(kod, t), "deger0": yer[i], "cikis": isl.cikis}
        degerler[t] = float(np.mean(yer))
        onceki_t = t
    return pd.Series(degerler, dtype=float)


def yillik(deger: pd.Series) -> float | None:
    d = deger.dropna()
    if len(d) < 2:
        return None
    yil = (d.index[-1] - d.index[0]).days / 365.25
    return float((d.iloc[-1] / d.iloc[0]) ** (1 / yil) - 1) if yil > 0 and d.iloc[0] > 0 else None


def rastgele_kiyas(sonuc: Sonuc, kesit_tarihleri, havuz, gunluk, bitis, nakit=None, sektor=None,
                   adet: int = RASTGELE_ADET, tohum: int = TOHUM, temettu=None, esik: float | None = None,
                   yollar: list | None = None) -> dict | None:
    """Stratejinin yıllık getirisi, aynı işlem takvimindeki rastgele portföylerin yüzde kaçından iyi?"""
    s = yillik(sonuc.deger)
    if s is None or not sonuc.islemler:
        return None
    rng, f = np.random.default_rng(tohum), Fiyat(gunluk)
    r = []
    for _ in range(adet):
        yol = rastgele_yol(sonuc.islemler, kesit_tarihleri, havuz, gunluk, bitis, rng, nakit, sektor, f, temettu)
        if yollar is not None:
            yollar.append(yol)
        y = yillik(yol)
        if y is not None:
            r.append(y)
    if not r:
        return None
    r = np.array(r)
    from src import dogruluk as dg

    esik = dg.RASTGELE_ESIK if esik is None else esik
    yuzdelik = float((r < s).mean())
    return {"strateji": s, "rastgele_medyan": float(np.median(r)), "rastgele_p90": float(np.quantile(r, esik)),
            "yuzdelik": yuzdelik, "gecti": yuzdelik >= esik, "adet": len(r), "dagilim": r}


# ----------------------------------------------------------------- ölçüler
BOS_SERI = pd.Series(dtype=float, index=pd.DatetimeIndex([]))   # indirilemeyen kıyas serisi yerine


def kayan_getiriler(deger: pd.Series, ay: int) -> pd.Series:
    """Her kontrol gününden `ay` ay sonrasına getiri (çakışan pencereler)."""
    d = deger.dropna()
    out = {}
    for t in d.index:
        hedef = t + pd.DateOffset(months=ay)
        sonra = d[d.index >= hedef - pd.Timedelta(days=5)]
        if len(sonra) and sonra.index[0] <= hedef + pd.Timedelta(days=20):
            out[t] = float(sonra.iloc[0] / d.loc[t] - 1)
    return pd.Series(out, dtype=float)


def seri_kayan(seri: pd.Series, tarihler, ay: int) -> pd.Series:
    s = pd.to_numeric(seri, errors="coerce").dropna()
    if s.empty or not isinstance(s.index, pd.DatetimeIndex):   # indirilemeyen kıyas serisi: ölçü yok, çökme yok
        return pd.Series(dtype=float)
    out = {}
    for t in tarihler:
        a, b = s[s.index <= t], s[s.index <= t + pd.DateOffset(months=ay)]
        if len(a) and len(b) and s.index[-1] >= t + pd.DateOffset(months=ay) - pd.Timedelta(days=10):
            out[t] = float(b.iloc[-1] / a.iloc[-1] - 1)
    return pd.Series(out, dtype=float)


def en_buyuk_dusus(deger: pd.Series) -> float | None:
    d = deger.dropna()
    return float((d / d.cummax() - 1).min()) if len(d) else None


def ozet(sonuc: Sonuc, kiyas: dict[str, pd.Series], ezme: float = 0.10) -> dict:
    """Yıllık getiri, reel, kayan 6/12 ay: ortalama, TÜFE'yi / endeksleri yenme oranı."""
    d = sonuc.deger
    o = {"Yıllık getiri": yillik(d), "En büyük düşüş": en_buyuk_dusus(d), "İşlem": len(sonuc.islemler)}
    tufe = kiyas.get("TÜFE")
    if tufe is not None and len(tufe) and len(d) >= 2:
        y_t = yillik(pd.to_numeric(tufe, errors="coerce").dropna().reindex(d.index, method="ffill"))
        o["Yıllık TÜFE"] = y_t
        if o["Yıllık getiri"] is not None and y_t is not None:
            o["Yıllık reel"] = (1 + o["Yıllık getiri"]) / (1 + y_t) - 1
    for ay in (6, 12):
        k = kayan_getiriler(d, ay)
        o[f"{ay} ay ort."] = float(k.mean()) if len(k) else None
        for ad_, s in kiyas.items():
            if s is None or not len(s):
                continue
            ks = seri_kayan(s, k.index, ay).reindex(k.index)
            ok = ks.notna()
            if not ok.any():
                continue
            if ad_ == "TÜFE":
                reel = (1 + k[ok]) / (1 + ks[ok]) - 1
                o[f"{ay} ay TÜFE'yi yenme"] = float((reel > 0).mean())
                o[f"{ay} ay TÜFE'yi açık farkla yenme"] = float((reel > ezme * ay / 12).mean())
            else:
                o[f"{ay} ay yenme: {ad_}"] = float((k[ok] > ks[ok]).mean())
    kapali = [i for i in sonuc.islemler if i.getiri is not None]
    if kapali:
        sure = [((i.cikis or d.index[-1]) - i.giris).days / 30.4 for i in kapali]
        o["Ort. tutma (ay)"] = float(np.mean(sure))
        o["Kârlı işlem oranı"] = float(np.mean([i.getiri > 0 for i in kapali]))
    return o


def sektor_dagilimi(sonuc: Sonuc) -> pd.DataFrame:
    if not sonuc.islemler:
        return pd.DataFrame()
    df = pd.DataFrame([{"Sektör": i.sektor or "–", "getiri": i.getiri} for i in sonuc.islemler])
    g = df.groupby("Sektör").agg(Alım=("getiri", "size"), Ortalama=("getiri", "mean"))
    g["Pay"] = g["Alım"] / g["Alım"].sum()
    return g.sort_values("Alım", ascending=False)


# ----------------------------------------------------------------- rapor
def _y(v):
    return "–" if v is None or pd.isna(v) else f"%{v*100:+.0f}"


def _o(v):
    return "–" if v is None or pd.isna(v) else f"%{v*100:.0f}"


def _kiyas_md(ad_: str, r: dict | None) -> str:
    if not r:
        return f"- **{ad_}:** hesaplanamadı (işlem yok)."
    durum = "**geçti**" if r["gecti"] else "**geçmedi**"
    return (f"- **{ad_}:** strateji yıllık {_y(r['strateji'])}; rastgele {r['adet']} portföyün ortancası "
            f"{_y(r['rastgele_medyan'])}, en iyi %10'un eşiği {_y(r['rastgele_p90'])}. Strateji rastgelelerin "
            f"**%{r['yuzdelik']*100:.0f}'inden** iyi. Ölçüt (%90): {durum}.")


SATIRLAR = ["Yıllık getiri", "Yıllık reel", "En büyük düşüş", "6 ay ort.", "6 ay TÜFE'yi yenme",
            "6 ay TÜFE'yi açık farkla yenme", "12 ay ort.", "12 ay TÜFE'yi yenme", "12 ay TÜFE'yi açık farkla yenme",
            "6 ay yenme: BIST 100", "12 ay yenme: BIST 100", "12 ay yenme: BIST 50", "12 ay yenme: BIST 30",
            "12 ay yenme: Katılım fonu",
            "İşlem", "Ort. tutma (ay)", "Kârlı işlem oranı"]


def ozet_tablosu(ozetler: dict[str, dict]) -> str:
    satir = ["| Ölçü | " + " | ".join(ozetler) + " |", "|---|" + "---|" * len(ozetler)]
    for k in SATIRLAR:
        hucre = []
        for o in ozetler.values():
            v = o.get(k)
            if k in ("İşlem",):
                hucre.append("–" if v is None else f"{v:.0f}")
            elif k == "Ort. tutma (ay)":
                hucre.append("–" if v is None else f"{v:.1f}")
            elif "yenme" in k or "oranı" in k:
                hucre.append(_o(v))
            else:
                hucre.append(_y(v))
        satir.append(f"| {k} | " + " | ".join(hucre) + " |")
    return "\n".join(satir)


def rapor(s: dict) -> str:
    r = [f"# Değer + tutma + kâr alma yöntemi (Kuzey Borsa yöntemi) geçmiş testi ({date.today():%d.%m.%Y})", "",
         "Bilgi amaçlıdır, yatırım tavsiyesi değildir. Kurallar sonuçlara bakılmadan önce yazıldı "
         "(config/on_kayit.yaml, kuzey_testi). Her karar o gün bilinen fiyat ve açıklanmış bilançoyla verildi.", "",
         f"Dönem: {s['bas']:%d.%m.%Y} - {s['bit']:%d.%m.%Y}. Evren: her ay o günün en likit 100 hissesi "
         f"(borsadan sonradan çıkanlar dahil: {s.get('cikan', 0)}); adil değer bu hisselerin ortalama "
         f"%{s.get('kapsama', 0)*100:.0f}'inde hesaplanabildi (bankalar/sigortalar mali arşivde olmadığı için yok).", "",
         "## Kurallar", ""]
    r += [f"- **{k}:** {v}" for k, v in VARYANTLAR.items()]
    r += ["- Alım: adil değerin en az %20 altı + son 12 ay kârlı + faaliyet kârı enflasyondan hızlı büyüyor + "
          "net borç/FAVÖK < 3. En çok 10 hisse, boş yer katılım fonunda.", "",
          "## Sonuç tablosu", "", ozet_tablosu(s["ozetler"]), "",
          "\"Açık farkla\": enflasyonun üstünde yıllık en az 10 puan (6 ayda 5 puan). Yenme oranları her aydan "
          "başlayan 6/12 aylık pencerelerin yüzde kaçında kazanıldığıdır.", "",
          "## Şans kontrolü: aynı alım-satım günlerinde rastgele hisse", ""]
    for v in VARYANTLAR:
        r.append(f"**{v}**")
        r.append(_kiyas_md("R1 (değerlenebilen likit evrenden rastgele)", s["r1"].get(v)))
        r.append(_kiyas_md("R2 (aldığı hissenin sektöründen rastgele)", s["r2"].get(v)))
        r.append("")
    r += ["Nasıl okunur: R1 geçilirse yöntem şanstan ayrışıyor. R2'nin ortancası R1'inkinden yüksekse yöntemin "
          "seçtiği **sektörler** iyiydi; strateji R2'yi de geçiyorsa sektör içinde **hisse** seçimi de iyiydi.", ""]
    r += ["## Sektör ve hisse ayrıştırması (K1)", ""]
    a1, a2 = s["r1"].get("K1"), s["r2"].get("K1")
    if a1 and a2:
        r.append(f"- Sektör katkısı (R2 ortanca − R1 ortanca): {_y(a2['rastgele_medyan'] - a1['rastgele_medyan'])} yıllık")
        r.append(f"- Hisse seçimi katkısı (strateji − R2 ortanca): {_y(a1['strateji'] - a2['rastgele_medyan'])} yıllık")
        r.append("")
    sd = s.get("sektor")
    if sd is not None and len(sd):
        r += ["| Sektör | Alım | Pay | Ortalama işlem getirisi |", "|---|---|---|---|"]
        for sek, x in sd.head(15).iterrows():
            r.append(f"| {sek} | {x['Alım']:.0f} | {_o(x['Pay'])} | {_y(x['Ortalama'])} |")
        r.append("")
    r += ["## Aşırı uyum kontrolü (Deflated Sharpe, 6 aylık TÜFE üstü getiri)", ""] + s["dsr"] + [""]
    r += [s.get("kilit", ""), "", "## İşlemler (K1)", "",
          "| Hisse | Sektör | Alım kararı | Satış kararı | Neden | Getiri |", "|---|---|---|---|---|---|"]
    for i in s["islemler"]:
        r.append(f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | {i.cikis:%m.%Y} | {i.neden} | {_y(i.getiri)} |"
                 if i.cikis is not None else
                 f"| {i.kod} | {i.sektor or '–'} | {i.giris:%m.%Y} | – | {i.neden} | {_y(i.getiri)} |")
    bugun = s.get("bugun")
    if bugun is not None and len(bugun):
        r += ["", "## Son kontrol gününde alım kuralını geçenler (bilgi; geri test sonucu geçmediyse karar kuralı değildir)", "",
              bugun.to_markdown(index=False)]
    r += ["", "## Sınırlar", "",
          "- Pay sayısı bugünkü piyasa değerinden geriye taşındı: sonradan bedelli artırım yapan şirketler geçmişte "
          "olduğundan pahalı görünebilir.",
          "- Bankalar ve sigortalar mali arşivde yok, testte yer almadılar.",
          "- Kuzey Borsa'nın kendi değerlemesi (öznel düzeltmeler, sektör bilgisi, yönetim görüşmeleri) kurala "
          "dökülemez; burada sınanan, anlatılan yöntemin kurala dökülebilen iskeletidir.",
          "- Yorum ve işlem maliyeti (komisyon, alış-satış farkı) dahil değil; işlem sayısı az olduğu için etkisi küçük."]
    return "\n".join(r)


# ----------------------------------------------------------------- ana akış
def kesit_isaretli(t, gunluk, endeks, pay, mali, sektor) -> pd.DataFrame:
    df = tt.kesit(t, gunluk, endeks, pay, mali, n_likit=IZLEME_LIKIT)
    if df.empty:
        return df
    df["likit_sira"] = np.arange(len(df))           # kesit işlem tutarına göre sıralı (0 = en likit)
    df["likit"] = df["likit_sira"] < ALIM_LIKIT
    yy, cc = tt.aciklanmis_son_ceyrek(t.date())
    ek = []
    for kod in df.index:
        pdg = df.at[kod, "kapanis"] * pay.get(kod, np.nan)
        v = mali.get(kod) or {}
        ek.append({"kod": kod, **ad.buyukluk_ve_gecmis(v, gunluk[kod], pay.get(kod), t, yy, cc, pdg),
                   "reel_faaliyet": reel_buyume(v, "faaliyet", yy, cc), "reel_net": reel_buyume(v, "net", yy, cc),
                   "reel_faaliyet_onceki": reel_buyume(v, "faaliyet", *tt.onceki(yy, cc))})
    df = df.join(pd.DataFrame(ek).set_index("kod"))
    df = ad.adil_deger_hesapla(df, sektor)
    # 200 günlük ortalama (fiyat_ozeti'ndeki ort_ustu) zaten var
    return isaretle(df)


def veri_yukle(bitis: pd.Timestamp, tarihler: list | None = None) -> dict:
    """Testin verisi: kontrol günleri, günlük fiyatlar (borsadan çıkanlar dahil, bitis'e kadar), BIST 100, pay
    sayısı, mali tablolar, sektör. main, test_verisi ve src/adil_test.py kullanır."""
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import evren, veri
    from src import evren_gecmisi as eg

    bugun = pd.Timestamp(date.today())
    kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    gunluk = {}
    for kod in kodlar:
        try:
            g = veri.fiyat_gecmisi(kod, "10y")
            if len(g) > 300:
                gunluk[kod] = g
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    endeks = veri.endeks_gecmisi("XU100", "10y")["Close"]
    cikan = eg.gunluge_ekle(gunluk, eg.arsiv_oku())
    print(f"[bilgi] {len(gunluk)} hisse, borsadan çıkan {len(cikan)}", file=sys.stderr)
    # Kilitli dönemin fiyatları hiç kullanılmasın
    gunluk = {k: _kes(g, bitis) for k, g in gunluk.items()}
    gunluk = {k: g for k, g in gunluk.items() if len(g) > 0}
    endeks = endeks[endeks.index <= bitis]

    tarihler = list(tarihler) if tarihler is not None else kontrol_tarihleri(BASLANGIC, bitis)
    adaylar: set[str] = set()
    for t in tarihler:
        tutar = {}
        for k, g in gunluk.items():
            gg = g[g.index <= t].tail(126)
            if len(gg) > 60:
                tutar[k] = float((gg["Close"] * gg["Volume"]).mean())
        adaylar |= set(sorted(tutar, key=lambda k: -np.nan_to_num(tutar[k]))[:110])
    son = tt.aciklanmis_son_ceyrek(bugun.date())
    ceyrekler, (y, c) = [], (2017, 1)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)

    def pay_sayisi(kod):
        try:
            pd_ = bp.Ticker(kod).info.get("marketCap")
            son_k = float(veri.fiyat_gecmisi(kod, "10y")["Close"].iloc[-1])
            return kod, (pd_ / son_k) if pd_ else np.nan
        except Exception:
            return kod, np.nan

    with ThreadPoolExecutor(max_workers=6) as h:
        mali = dict(zip(adaylar, h.map(lambda k: tt.mali_veri(k, ceyrekler), adaylar)))
        pay = dict(h.map(pay_sayisi, adaylar))
    sektor = pd.Series(evren.sektor_haritasi())
    return {"tarihler": tarihler, "gunluk": gunluk, "endeks": endeks, "pay": pay, "mali": mali, "sektor": sektor,
            "cikan": cikan}


def kiyas_serileri(endeks: pd.Series, bitis: pd.Timestamp) -> tuple[dict, pd.Series | None]:
    """Kıyas serileri (TÜFE, BIST 100/50/30, katılım fonu) ve nakit (katılım fonu) serisi, bitis'e kadar."""
    from src import veri
    from src.geri_test import tufe_endeksi, veri_hazirla
    from src.temel_skor import kurallari_oku

    kurallar = kurallari_oku()
    _, _, karsilastirma, _, enflasyon = veri_hazirla({**kurallar["geri_test"], "evren_endeks": "XU030"})
    for deneme in range(2):   # TÜFE kaynağı anlık boş dönebiliyor (10.12.2026 dip testi çalıştırması): iki kez daha dene
        if enflasyon is not None:
            break
        time.sleep(30)
        try:
            enflasyon = tufe_endeksi(endeks.index[0].strftime("%Y-%m-%d"))
        except Exception as e:
            print(f"[uyari] enflasyon yeniden deneme {deneme + 1}/2: {e}", file=sys.stderr)
    nakit = next((s for a, s in karsilastirma.items() if a.startswith("Katılım fonu")), None)
    kiyas = {"TÜFE": enflasyon if enflasyon is not None else BOS_SERI.copy(), "BIST 100": endeks}
    for kod, ad_ in (("XU050", "BIST 50"), ("XU030", "BIST 30")):
        try:
            s = veri.endeks_gecmisi(kod, "10y")["Close"]
            kiyas[ad_] = s[s.index <= bitis]
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    if nakit is not None:
        kiyas["Katılım fonu"] = nakit
    kiyas = {k: (v[v.index <= bitis] if len(v) else v) for k, v in kiyas.items()}
    return kiyas, nakit


def test_verisi(test_adi: str = TEST_ADI, bitis_zorla: pd.Timestamp | None = None, tarihler_zorla: list | None = None):
    """Kilit + veri + kıyas (dip_testi, alfa_testi, kuzey_alimlari kullanır).
    Dönüş: bitis, kilit_acik, tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, cikan."""
    from src import dogruluk as dg
    from src import tms29

    tms29.yukle()
    bugun = pd.Timestamp(date.today())
    if bitis_zorla is not None:      # betimleyici incelemeler (kural sınaması değil): kilit kullanılmaz
        acik, bitis = False, bitis_zorla
    else:
        acik = dg.kilit_acik_mi(test_adi)
        if acik:
            dg.kilit_acilisi_kaydet(test_adi)
        bitis = bugun if acik else min(GELISTIRME_BITIS, dg.kilit_tarihi() - pd.Timedelta(days=1))
    v = veri_yukle(bitis, tarihler_zorla)
    kiyas, nakit = kiyas_serileri(v["endeks"], bitis)
    return (bitis, acik, v["tarihler"], v["gunluk"], v["endeks"], v["pay"], v["mali"], v["sektor"], kiyas, nakit,
            v["cikan"])


def main() -> int:
    from src import dogruluk as dg

    bitis, acik, tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, cikan = test_verisi(TEST_ADI)
    s = calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis)
    s.update(cikan=len(cikan), kilit=dg.kilit_md(TEST_ADI, acik))
    metin = rapor(s)
    yol = KOK / "raporlar" / f"kuzey_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


def calistir(tarihler, gunluk, endeks, pay, mali, sektor, kiyas, nakit, bitis, adet: int = RASTGELE_ADET,
             kaydet: bool = True) -> dict:
    """Veri yüklendikten sonraki tüm hesap (rapor sözlüğü döner)."""
    from src import dogruluk as dg

    kesitler = {}
    for t in tarihler:
        df = kesit_isaretli(t, gunluk, endeks, pay, mali, sektor)
        if len(df):
            kesitler[t] = df
            print(f"[bilgi] {t.date()}: adil değer %{df['potansiyel'].notna().mean()*100:.0f}, "
                  f"alım adayı {int(df['al'].sum())}", file=sys.stderr)
    kt = sorted(kesitler)
    havuz = havuzlar(kesitler)
    sonuclar = {v: simule(kesitler, gunluk, v, bitis, nakit, sektor) for v in VARYANTLAR}
    ozetler = {v: ozet(sonuclar[v], kiyas) for v in VARYANTLAR}
    bas = kt[0] if kt else BASLANGIC
    for ad_, s in kiyas.items():
        if ad_ == "TÜFE" or s is None or not len(s):
            continue
        ss = s[(s.index >= bas) & (s.index <= bitis)]
        dd = ss.reindex(pd.DatetimeIndex(kt), method="ffill").dropna()
        ozetler[ad_] = ozet(Sonuc(dd), {"TÜFE": kiyas["TÜFE"]})
    r1 = {v: rastgele_kiyas(sonuclar[v], kt, havuz, gunluk, bitis, nakit, adet=adet) for v in VARYANTLAR}
    r2 = {v: rastgele_kiyas(sonuclar[v], kt, havuz, gunluk, bitis, nakit, sektor, adet=adet) for v in VARYANTLAR}
    dsr = []
    for v in VARYANTLAR:
        x = dg.fazla_getiri(sonuclar[v].deger, kiyas["TÜFE"], bas, bitis, ay=6)
        if kaydet:
            dg.deneme_kaydet(TEST_ADI, v, "6 ay", x)
        dsr.append(dg.dsr_md(v, dg.deflated_sharpe(x, dg.deneme_sayisi(), dg.sharpe_varyansi("6 ay"))))
    bugun_df = None
    if kt:
        d = kesitler[kt[-1]]
        d = d[d["al"]].sort_values("potansiyel", ascending=False).head(15)
        bugun_df = pd.DataFrame({"Hisse": d.index, "Potansiyel": d["potansiyel"].map(_y),
                                 "Reel faaliyet kârı büyümesi": d["reel_faaliyet"].map(_y),
                                 "Sektör": [sektor.get(k, "–") for k in d.index]})
    return {"bas": bas, "bit": bitis, "ozetler": ozetler, "r1": r1, "r2": r2, "dsr": dsr,
         "kapsama": float(np.mean([df["potansiyel"].notna().mean() for df in kesitler.values()])) if kesitler else 0.0,
         "sektor": sektor_dagilimi(sonuclar["K1"]), "islemler": sonuclar["K1"].islemler, "bugun": bugun_df}


def _kes(g: pd.DataFrame, bitis: pd.Timestamp) -> pd.DataFrame:
    """bitis sonrasını at; borsadan çıkma işaretini koru (kesilen hisse 'çıktı' sayılmaz)."""
    k = g[g.index <= bitis]
    k.attrs = dict(g.attrs)
    if g.index[-1] > bitis:
        k.attrs.pop("borsadan_cikti", None)
    return k


if __name__ == "__main__":
    raise SystemExit(main())
