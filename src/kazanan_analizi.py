"""BIST 100'ü açık farkla geçen hisselerin hareketten ÖNCEKİ ortak özellikleri (2020-2025) ve
"kaymağı yenmiş" büyük hisseler. Yalnızca bilgi; canlı kuralları DEĞİŞTİRMEZ.

Soru: 2020-2025'te endeksi açık farkla geçen hisseler, yükselişten önce (o gün bilinebilecek verilerle) neyle
ayrılıyordu? Ve geçmişte çok kazandırıp sonra yerinde sayan büyük şirketlerin ortak noktası ne?

KURALLAR (sonuca bakılmadan önce sabitlendi, sonuca göre değiştirilmez):
- Kohortlar: 2020-06-15'ten 2024-12-15'e her 6 ayda bir (10 kohort). Kontrol kohortları (keşifte kullanılmaz):
  2025-06-16 ve 2025-12-01 (sonuçları 2026'da).
- Evren: her kohort tarihinde, o tarihteki 6 aylık ortalama işlem tutarına göre en likit 250 hisse (en az 60 işlem
  günü geçmişi olan). Bugünkü endeks bileşimi kullanılmaz. Hisse listesi bugün işlem gören tüm hisselerdir
  (XUTUM); 2020-2025 arasında borsadan çıkan şirketler veride YOK (hayatta kalma yanılgısı, raporda yazılır).
- Kazanan: alım ertesi işlem gününün açılışında, 12 ay sonraki getirisi BIST 100'ün en az %50 üstünde
  ((1+r)/(1+r_endeks) - 1 >= 0.50). 6 aylık ufuk için eşik %25.
- Özellikler yalnızca kohort tarihinde bilinenlerle hesaplanır: fiyat ve hacim o güne kadar, bilanço o gün
  açıklanmış son çeyrek (çeyrek sonu + 75 gün, yıl sonu + 100 gün), sermaye artırımı o güne kadar gerçekleşmiş.
  "Sonraki 6 ayda bedelsiz" ayrı tabloda, kısmen sonradan bilinen bilgi olarak gösterilir; aday sayılmaz.
- Umut verici özellik ölçütü (hepsi gerekir):
  (a) grubun kazanan oranı kohort ortalamasında taban oranın en az 1.3 katı,
  (b) kohortların en az %70'inde grubun kazanan oranı geri kalandan yüksek,
  (c) grupta kohort başına ortalama en az 10 hisse,
  (d) iki kontrol kohortunda da grubun ortanca göreceli getirisi geri kalanınkinden yüksek.
- "Kaymağı yenmiş" analizi: her kohortta piyasa değerine göre en büyük 30 hisse içinde, geçmiş 3 yıl göreceli
  getirisi, kâr marjının kendi geçmişine göre konumu ve PD/DD'nin kendi geçmişine göre konumu.

    python -m src.kazanan_analizi   -> raporlar/kazanan_analizi_<tarih>.md
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import etiketler as et
from src import temel_test as tt

KOK = Path(__file__).resolve().parent.parent
KOHORTLAR = [pd.Timestamp(f"{y}-{m}-15") for y in range(2020, 2025) for m in (6, 12)]
KONTROL = [pd.Timestamp("2025-06-16"), pd.Timestamp("2025-12-01")]
N_EVREN = 250
N_BUYUK = 30
UFUK_12, UFUK_6 = 365, 182
ESIK_12, ESIK_6 = 0.50, 0.25
LIFT_ESIK, TUTARLILIK_ESIK, MIN_GRUP = 1.3, 0.70, 10

# Özellik -> (açıklama, tür). tür: "ikili" (True/False) veya "uclu" (kohort içi üçte bir dilim)
OZELLIKLER = {
    "olcek": ("Ölçek (piyasa değeri sırası: büyük ilk 30, orta 31-100, küçük 101+)", "kategori"),
    "likit100_disi": ("O günkü en likit 100'ün dışında (BIST 100 dışı benzeri)", "ikili"),
    "gg6": ("Son 6 ay endekse göre getiri", "uclu"),
    "gg12": ("Son 12 ay endekse göre getiri", "uclu"),
    "gg36": ("Son 3 yıl endekse göre getiri", "uclu"),
    "zirveye_uzaklik": ("52 haftalık zirveye uzaklık (üst dilim = zirveye yakın)", "uclu"),
    "oynaklik": ("Yıllık oynaklık", "uclu"),
    "hacim_artisi": ("İlgi artışı: son 3 ay işlem tutarı / son 12 ay ortalaması", "uclu"),
    "halka_arz_2y": ("Halka arzın üzerinden 2 yıldan az geçmiş", "ikili"),
    "bedelsiz_12a": ("Son 12 ayda bedelsiz yapmış", "ikili"),
    "bedelsiz_buyuk_12a": ("Son 12 ayda %100 ve üstü bedelsiz yapmış", "ikili"),
    "bedelli_12a": ("Son 12 ayda bedelli sermaye artırımı yapmış", "ikili"),
    "fk": ("F/K", "uclu"),
    "pddd": ("PD/DD", "uclu"),
    "roe": ("Özkaynak kârlılığı (ROE)", "uclu"),
    "zarar": ("Son 12 ayda zarar", "ikili"),
    "kar_sicramasi": ("Kâr sıçraması: son 12 ay net kâr, bir yıl öncekinin 2 katı ve üstü", "ikili"),
    "zarardan_kara": ("Zarardan kâra geçiş (son 12 ay)", "ikili"),
    "satis_buyumesi": ("Satış büyümesi (yıllık, nominal)", "uclu"),
    "borc_azaltma": ("Borç azaltma: net borç / özkaynak bir yılda 0.10+ düşmüş", "ikili"),
    "net_nakit": ("Net nakit (nakit > finansal borç)", "ikili"),
    "favok_marj_degisim": ("FAVÖK marjı eğilimi (1 yıllık değişim)", "uclu"),
    "marj_zirve": ("Marj zirvede: FAVÖK marjı kendi 3 yıllık ortancasının 5+ puan üstünde", "ikili"),
    "marj_dip": ("Marj dipte: FAVÖK marjı kendi 3 yıllık ortancasının 5+ puan altında", "ikili"),
    "pddd_kendi": ("PD/DD kendi 3 yıllık ortancasına oranı", "uclu"),
}
SONRADAN = {"bedelsiz_sonraki_6a": "Sonraki 6 ayda bedelsiz (karar çoğu zaman önceden duyurulur; tam bilinmez)"}


# ----------------------------------------------------------------- sermaye artırımları
def sermaye_olaylari(splits: pd.DataFrame | None) -> pd.DataFrame:
    """borsapy Ticker.splits -> tarih sıralı [tarih, sermaye, bedelli, bedelsiz] (oranlar 1.0 = %100)."""
    if splits is None or len(splits) == 0:
        return pd.DataFrame(columns=["sermaye", "bedelli", "bedelsiz"], index=pd.DatetimeIndex([]), dtype=float)
    df = pd.DataFrame(index=pd.to_datetime(splits.index).tz_localize(None))
    al = lambda k: pd.to_numeric(splits[k], errors="coerce").fillna(0).values if k in splits else 0.0
    df["sermaye"] = pd.to_numeric(splits["Capital"], errors="coerce").values if "Capital" in splits else np.nan
    df["bedelli"] = al("RightsIssue") / 100
    df["bedelsiz"] = (al("BonusFromCapital") + al("BonusFromDividend")) / 100
    return df.sort_index()


def pay_sayisi_carpani(olaylar: pd.DataFrame, t: pd.Timestamp) -> float:
    """t'deki piyasa değeri = düzeltilmiş kapanış × bugünkü pay sayısı × bu çarpan.
    Düzeltilmiş fiyat bedelsizlere göre geriye düzeltilmiştir; bedelli artırım ise pay sayısını gerçekten
    artırır, bu yüzden t'den sonraki bedelliler kadar t'deki pay sayısı daha azdır."""
    c = 1.0
    for _, r in olaylar[olaylar.index > t].iterrows():
        toplam = 1 + r["bedelli"] + r["bedelsiz"]
        c *= (1 + r["bedelsiz"]) / toplam if toplam > 0 else 1.0
    return c


def sermaye_ozellikleri(olaylar: pd.DataFrame, t: pd.Timestamp) -> dict:
    once = olaylar[(olaylar.index <= t) & (olaylar.index > t - pd.Timedelta(days=365))]
    sonra = olaylar[(olaylar.index > t) & (olaylar.index <= t + pd.Timedelta(days=182))]
    return {"bedelsiz_12a": bool((once["bedelsiz"] > 0).any()),
            "bedelsiz_buyuk_12a": bool((once["bedelsiz"] >= 1.0).any()),
            "bedelli_12a": bool((once["bedelli"] > 0).any()),
            "bedelsiz_sonraki_6a": bool((sonra["bedelsiz"] > 0).any())}


# ----------------------------------------------------------------- fiyat özellikleri
def _goreceli(k: pd.Series, e: pd.Series, gun: int) -> float | None:
    if len(k) <= gun or len(e) <= gun:
        return None
    return float((k.iloc[-1] / k.iloc[-1 - gun]) / (e.iloc[-1] / e.iloc[-1 - gun]) - 1)


def fiyat_ozellikleri(g: pd.DataFrame, endeks: pd.Series, t: pd.Timestamp, veri_basi: pd.Timestamp) -> dict | None:
    """Yalnızca t ve öncesi. En az 60 işlem günü gerekir (yeni halka arzlar da girsin)."""
    g = g[g.index <= t]
    e = endeks[endeks.index <= t]
    if len(g) < 60 or len(e) < 60:
        return None
    k = g["Close"].dropna()
    ee = e.reindex(k.index).ffill().dropna()
    k = k.reindex(ee.index)
    tutar = (g["Close"] * g["Volume"]) if "Volume" in g else pd.Series(np.nan, index=g.index)
    ilk = g.index[0]
    ek = et.fiyat_olcumleri(g["Close"], endeks)
    return {
        "gg24": ek["gg24"], "gg_once": ek["gg_once"], "sinir_gun63": ek["sinir_gun63"],
        "kapanis": float(k.iloc[-1]),
        "tutar26": float(tutar.tail(126).mean()),
        "gg6": _goreceli(k, ee, 126), "gg12": _goreceli(k, ee, 252), "gg36": _goreceli(k, ee, 756),
        "zirveye_uzaklik": float(k.iloc[-1] / k.tail(252).max() - 1),
        "oynaklik": float(k.pct_change().tail(252).std() * np.sqrt(252)),
        "hacim_artisi": (float(tutar.tail(63).mean() / tutar.tail(252).mean())
                         if len(tutar) >= 120 and tutar.tail(252).mean() > 0 else None),
        # Veri başlangıcına çok yakın ilk işlem günü halka arz sayılmaz (verinin başladığı yerdir)
        "halka_arz_2y": bool(ilk > veri_basi + pd.Timedelta(days=30) and ilk > t - pd.Timedelta(days=730)),
    }


def goreceli_ileri(g: pd.DataFrame, endeks_g: pd.DataFrame, t: pd.Timestamp, gun: int) -> tuple[float | None, float | None]:
    r = tt.ileri_getiri(g, t, gun)
    re = tt.ileri_getiri(endeks_g, t, gun)
    if r is None or re is None:
        return r, None
    return r, (1 + r) / (1 + re) - 1


# ----------------------------------------------------------------- bilanço özellikleri
def _marj(v: dict, y: int, c: int) -> float | None:
    s, f, a = tt.ttm(v, "satis", y, c), tt.ttm(v, "faaliyet", y, c), tt.ttm(v, "amortisman", y, c)
    if not s or s <= 0 or f is None or a is None:
        return None
    return (f + abs(a)) / s


def bilanco_ozellikleri(v: dict, t: pd.Timestamp, pdg_fonk) -> dict:
    """pdg_fonk(tarih) -> o tarihteki piyasa değeri (TL) ya da None."""
    y, c = tt.aciklanmis_son_ceyrek(t.date())
    pdg = pdg_fonk(t)
    g = tt.gostergeler(v, y, c, pdg)
    y0, c0 = tt.onceki(y, c, 4)
    net, net0 = tt.ttm(v, "net", y, c), tt.ttm(v, "net", y0, c0)
    s, s0 = tt.ttm(v, "satis", y, c), tt.ttm(v, "satis", y0, c0)

    def nb_oz(yy, cc):
        b, n, o = tt._deger(v, "fin_borc", yy, cc), tt._deger(v, "nakit", yy, cc), tt._deger(v, "ozkaynak", yy, cc)
        return (b - n) / o if None not in (b, n, o) and o > 0 else None

    nbo, nbo0 = nb_oz(y, c), nb_oz(y0, c0)
    b, n = tt._deger(v, "fin_borc", y, c), tt._deger(v, "nakit", y, c)
    # Kendi geçmişine göre: önceki 12 çeyrek (en az 6 dolu)
    marjlar, pdddler = [], []
    for k in range(1, 13):
        yy, cc = tt.onceki(y, c, k)
        m = _marj(v, yy, cc)
        if m is not None:
            marjlar.append(m)
        tq = t - pd.Timedelta(days=91 * k)
        yq, cq = tt.aciklanmis_son_ceyrek(tq.date())
        oz, p = tt._deger(v, "ozkaynak", yq, cq), pdg_fonk(tq)
        if oz and oz > 0 and p:
            pdddler.append(p / oz)
    marj = _marj(v, y, c)
    marj_fark = marj - float(np.median(marjlar)) if marj is not None and len(marjlar) >= 6 else None
    return {
        "fk": g["fk"], "pddd": g["pddd"], "roe": g["roe"],
        "zarar": None if net is None else net <= 0,
        "kar_sicramasi": None if net is None or net0 is None else bool(net > 0 and net0 > 0 and net >= 2 * net0),
        "zarardan_kara": None if net is None or net0 is None else bool(net > 0 and net0 <= 0),
        "satis_buyumesi": s / s0 - 1 if s and s0 and s0 > 0 else None,
        "borc_azaltma": None if nbo is None or nbo0 is None else bool(nbo < nbo0 - 0.10),
        "net_nakit": None if b is None or n is None else bool(n > b),
        "favok_marj_degisim": g["favok_marj_degisim"],
        "favok_marji": marj, "piotroski": g["piotroski"],
        "bilanco_surprizi": et.bilanco_surprizi(v, y, c)[0], "surpriz_aciklama": et.bilanco_surprizi(v, y, c)[1],
        "marj_zirve": None if marj_fark is None else bool(marj_fark > 0.05),
        "marj_dip": None if marj_fark is None else bool(marj_fark < -0.05),
        "pddd_kendi": (g["pddd"] / float(np.median(pdddler))
                       if g["pddd"] and len(pdddler) >= 6 and np.median(pdddler) > 0 else None),
    }


# ----------------------------------------------------------------- kesit
def kesit(t: pd.Timestamp, gunluk: dict, endeks_g: pd.DataFrame, olaylar: dict, pay: dict, mali: dict,
          veri_basi: pd.Timestamp, sektor: dict | None = None, n: int = N_EVREN) -> pd.DataFrame:
    endeks = endeks_g["Close"]
    satirlar = []
    for kod, g in gunluk.items():
        f = fiyat_ozellikleri(g, endeks, t, veri_basi)
        if f and f["tutar26"] == f["tutar26"]:
            satirlar.append({"kod": kod, **f})
    if not satirlar:
        return pd.DataFrame()
    df = pd.DataFrame(satirlar).set_index("kod").sort_values("tutar26", ascending=False).head(n)
    df["likit_sira"] = np.arange(1, len(df) + 1)
    df["likit100_disi"] = df["likit_sira"] > 100
    rows = []
    for kod in df.index:
        ol = olaylar.get(kod, sermaye_olaylari(None))
        g = gunluk[kod]
        pay_k = pay.get(kod)

        def pdg_fonk(tq, g=g, ol=ol, pay_k=pay_k):
            if not pay_k or pay_k != pay_k:
                return None
            k = g["Close"][g.index <= tq]
            return float(k.iloc[-1] * pay_k * pay_sayisi_carpani(ol, tq)) if len(k) else None

        r6, g6 = goreceli_ileri(g, endeks_g, t, UFUK_6)
        r12, g12 = goreceli_ileri(g, endeks_g, t, UFUK_12)
        rows.append({"kod": kod, "piyasa_degeri": pdg_fonk(t), **sermaye_ozellikleri(ol, t),
                     **bilanco_ozellikleri(mali.get(kod) or {}, t, pdg_fonk),
                     "getiri6": r6, "goreceli6": g6, "getiri12": r12, "goreceli12": g12,
                     "sektor": (sektor or {}).get(kod, "diğer")})
    df = df.join(pd.DataFrame(rows).set_index("kod"))
    # Ölçek: piyasa değeri yoksa likidite sırası yerine geçer
    olcu = df["piyasa_degeri"].where(df["piyasa_degeri"].notna(), -df["likit_sira"].astype(float) * 1e-9)
    sira = olcu.rank(ascending=False, method="first")
    df["olcek_sira"] = sira
    df["olcek"] = np.where(sira <= N_BUYUK, "büyük", np.where(sira <= 100, "orta", "küçük"))
    df["deger_tuzagi"] = tt.deger_tuzagi(df.assign(fk=pd.to_numeric(df["fk"]), pddd=pd.to_numeric(df["pddd"]),
                                                    roe=pd.to_numeric(df["roe"]), piotroski=pd.to_numeric(df["piotroski"])))
    df["etiket"] = [", ".join(et.etiketle(r.to_dict(), r["olcek_sira"])
                              + et.etiketle_temel(bool(r["deger_tuzagi"]),
                                                  None if r["bilanco_surprizi"] is None else bool(r["bilanco_surprizi"])))
                    for _, r in df.iterrows()]
    df["kazanan12"] = df["goreceli12"].map(lambda v: None if v is None or v != v else bool(v >= ESIK_12))
    df["kazanan6"] = df["goreceli6"].map(lambda v: None if v is None or v != v else bool(v >= ESIK_6))
    df["tarih"] = t
    return df


# ----------------------------------------------------------------- özellik tablosu
def gruplar(df: pd.DataFrame, ozellik: str, tur: str) -> dict[str, pd.Series]:
    """Özellik -> {grup adı: maske}. Eksik değerli hisseler hiçbir gruba girmez."""
    s = df[ozellik]
    if tur == "ikili":
        b = s.map(lambda v: None if v is None or (isinstance(v, float) and v != v) else bool(v))
        return {"evet": b == True, "hayır": b == False}  # noqa: E712
    if tur == "kategori":
        return {k: s == k for k in ("büyük", "orta", "küçük")}
    x = pd.to_numeric(s, errors="coerce")
    if x.notna().sum() < 15:
        return {}
    q = x.rank(pct=True)
    return {"alt üçte bir": q <= 1 / 3, "orta": (q > 1 / 3) & (q <= 2 / 3), "üst üçte bir": q > 2 / 3}


def ozellik_tablosu(kesitler: dict[pd.Timestamp, pd.DataFrame], kontrol: dict[pd.Timestamp, pd.DataFrame],
                    ozellikler: dict = OZELLIKLER, hedef: str = "kazanan12", getiri: str = "goreceli12") -> pd.DataFrame:
    satirlar = []
    for oz, (aciklama, tur) in ozellikler.items():
        istat: dict[str, dict] = {}
        for t, df in kesitler.items():
            df = df[df[hedef].notna()]
            if oz not in df or not len(df):
                continue
            taban = df[hedef].astype(bool).mean()
            for ad, m in gruplar(df, oz, tur).items():
                d = istat.setdefault(ad, {"oran": [], "taban": [], "ustun": [], "n": [], "ort_getiri": []})
                gr, diger = df[m], df[~m & df[oz].notna()]
                if len(gr) == 0:
                    continue
                d["oran"].append(gr[hedef].astype(bool).mean())
                d["taban"].append(taban)
                d["n"].append(len(gr))
                d["ort_getiri"].append(float(pd.to_numeric(gr[getiri]).median()))
                if len(diger):
                    d["ustun"].append(gr[hedef].astype(bool).mean() > diger[hedef].astype(bool).mean())
        for ad, d in istat.items():
            if not d["oran"]:
                continue
            kontrol_sonuc = []
            for t, df in kontrol.items():
                df = df[df[getiri].notna()] if getiri in df else df.iloc[0:0]
                if oz not in df or len(df) < 15:
                    continue
                gm = gruplar(df, oz, tur).get(ad)
                if gm is None or gm.sum() == 0:
                    continue
                diger = df[~gm & df[oz].notna()]
                if len(diger):
                    kontrol_sonuc.append(float(pd.to_numeric(df[gm][getiri]).median())
                                         > float(pd.to_numeric(diger[getiri]).median()))
            oran, taban = float(np.mean(d["oran"])), float(np.mean(d["taban"]))
            lift = oran / taban if taban > 0 else np.nan
            tutarlilik = float(np.mean(d["ustun"])) if d["ustun"] else np.nan
            n_ort = float(np.mean(d["n"]))
            umut = bool(lift >= LIFT_ESIK and tutarlilik >= TUTARLILIK_ESIK and n_ort >= MIN_GRUP
                        and len(kontrol_sonuc) == len(kontrol) and len(kontrol) > 0 and all(kontrol_sonuc))
            satirlar.append({"ozellik": oz, "Özellik": aciklama, "Grup": ad, "Kohort": len(d["oran"]),
                             "Hisse/kohort": n_ort, "Kazanan oranı": oran, "Taban oran": taban, "Kat": lift,
                             "Geri kalandan iyi kohort": tutarlilik,
                             "Ortanca göreceli getiri": float(np.mean(d["ort_getiri"])),
                             "Kontrol (2025-26)": (f"{sum(kontrol_sonuc)}/{len(kontrol_sonuc)}" if kontrol_sonuc else "–"),
                             "Umut verici": umut})
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- kaymak analizi
def kaymak_tablosu(kesitler: dict[pd.Timestamp, pd.DataFrame]) -> pd.DataFrame:
    """En büyük 30 içinde: geçmişte çok kazandırmış / marjı zirvede / pahalılaşmış olanlar sonra ne yaptı?"""
    tanimlar = {
        "Son 3 yılda endeksi en çok geçen üçte bir": lambda d: d["gg36"].rank(pct=True) > 2 / 3,
        "Son 3 yılda endeksin en gerisinde kalan üçte bir": lambda d: d["gg36"].rank(pct=True) <= 1 / 3,
        "Marj kendi geçmişine göre zirvede": lambda d: d["marj_zirve"] == True,  # noqa: E712
        "Marj kendi geçmişine göre dipte": lambda d: d["marj_dip"] == True,  # noqa: E712
        "PD/DD kendi 3 yıllık ortancasının 1.5 katı ve üstü": lambda d: pd.to_numeric(d["pddd_kendi"]) >= 1.5,
        "PD/DD kendi ortancasının altında": lambda d: pd.to_numeric(d["pddd_kendi"]) < 1.0,
        "Üçü birden: 3 yılda çok kazandırmış + marj zirvede ya da PD/DD 1.5 kat":
            lambda d: (d["gg36"].rank(pct=True) > 2 / 3)
            & ((d["marj_zirve"] == True) | (pd.to_numeric(d["pddd_kendi"]) >= 1.5)),  # noqa: E712
    }
    satirlar = []
    for ad, f in tanimlar.items():
        n, yenen, ort, fark, ustun = [], [], [], [], []
        for t, df in kesitler.items():
            b = df[(df["olcek"] == "büyük") & df["goreceli12"].notna()]
            if len(b) < 10:
                continue
            m = f(b).fillna(False).astype(bool)
            if m.sum() == 0:
                continue
            gr, diger = b[m], b[~m]
            n.append(int(m.sum()))
            yenen.append(float((pd.to_numeric(gr["goreceli12"]) > 0).mean()))
            ort.append(float(pd.to_numeric(gr["goreceli12"]).median()))
            if len(diger):
                d = float(pd.to_numeric(gr["goreceli12"]).median() - pd.to_numeric(diger["goreceli12"]).median())
                fark.append(d)
                ustun.append(d > 0)
        if n:
            satirlar.append({"Büyük 30 içindeki grup": ad, "Kohort": len(n), "Hisse/kohort": float(np.mean(n)),
                             "Sonraki 12 ayda BIST 100'ü yenen": float(np.mean(yenen)),
                             "Ortanca göreceli getiri": float(np.mean(ort)),
                             "Diğer büyüklere göre fark": float(np.mean(fark)) if fark else np.nan,
                             "Diğerlerinden iyi kohort": float(np.mean(ustun)) if ustun else np.nan})
    return pd.DataFrame(satirlar)


def buyukler_bugun(gunluk: dict, endeks: pd.Series, pay: dict, olaylar: dict, mali: dict,
                   ara: pd.Timestamp, bugun: pd.Timestamp, n: int = N_BUYUK) -> pd.DataFrame:
    """Bugünün en büyük n şirketi: 2020-ara dönemi ve ara-bugün dönemi endekse göre; marj ve PD/DD o gün ve bugün."""
    bas = pd.Timestamp("2020-12-31")
    satirlar = []
    for kod, g in gunluk.items():
        k = g["Close"].dropna()
        if not pay.get(kod) or len(k[k.index <= bas]) == 0 or k.index[-1] < bugun - pd.Timedelta(days=10):
            continue
        satirlar.append({"kod": kod, "pd": float(k.iloc[-1] * pay[kod])})
    if not satirlar:
        return pd.DataFrame()
    secim = pd.DataFrame(satirlar).sort_values("pd", ascending=False).head(n)
    sonuc = []

    def fiyat(s: pd.Series, t):
        s = s[s.index <= t].dropna()
        return float(s.iloc[-1]) if len(s) else np.nan

    for kod in secim["kod"]:
        g, v, ol = gunluk[kod], mali.get(kod) or {}, olaylar.get(kod, sermaye_olaylari(None))
        k = g["Close"]
        once = (fiyat(k, ara) / fiyat(k, bas)) / (fiyat(endeks, ara) / fiyat(endeks, bas)) - 1
        sonra = (fiyat(k, bugun) / fiyat(k, ara)) / (fiyat(endeks, bugun) / fiyat(endeks, ara)) - 1

        def pdg(tq):
            return fiyat(k, tq) * pay[kod] * pay_sayisi_carpani(ol, tq)

        def bil(tq):
            y, c = tt.aciklanmis_son_ceyrek(tq.date())
            oz = tt._deger(v, "ozkaynak", y, c)
            return _marj(v, y, c), (pdg(tq) / oz if oz and oz > 0 else None)

        m0, p0 = bil(ara)
        m1, p1 = bil(bugun)
        sonuc.append({"Hisse": kod, "Piyasa değeri (mr TL)": float(secim.set_index("kod").at[kod, "pd"] / 1e9),
                      f"Endekse göre 12.2020-{ara:%m.%Y}": once, f"Endekse göre {ara:%m.%Y}-bugün": sonra,
                      f"FAVÖK marjı {ara:%m.%Y}": m0, "FAVÖK marjı bugün": m1,
                      f"PD/DD {ara:%m.%Y}": p0, "PD/DD bugün": p1})
    return pd.DataFrame(sonuc)


def donem_kazananlari(kesit_bas: pd.DataFrame, gunluk: dict, endeks: pd.Series, bit: pd.Timestamp,
                      olaylar: dict, n: int = 25) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Başlangıçta likit 250'de olanların bitişe kadar endekse göre getirisi; en iyi n ve özellik payları.
    Bu bölüm sonradan bakıştır (kazananı bilerek); yalnızca betimleme içindir."""
    e0 = float(endeks[endeks.index <= kesit_bas["tarih"].iloc[0]].iloc[-1])
    e1 = float(endeks[endeks.index <= bit].iloc[-1])
    rows = []
    t0 = kesit_bas["tarih"].iloc[0]
    for kod, r in kesit_bas.iterrows():
        k = gunluk[kod]["Close"].dropna()
        k1 = k[k.index <= bit]
        if k1.index[-1] < bit - pd.Timedelta(days=10):
            continue
        ol = olaylar.get(kod, sermaye_olaylari(None))
        donem = ol[(ol.index > t0) & (ol.index <= bit)]
        rows.append({"kod": kod, "goreceli": (float(k1.iloc[-1]) / r["kapanis"]) / (e1 / e0) - 1,
                     "olcek": r["olcek"], "likit100_disi": r["likit100_disi"], "fk": r.get("fk"),
                     "pddd": r.get("pddd"), "gg12": r.get("gg12"), "sektor": r.get("sektor"),
                     "bedelsiz_sayisi": int((donem["bedelsiz"] > 0).sum()),
                     "bedelli_sayisi": int((donem["bedelli"] > 0).sum())})
    df = pd.DataFrame(rows).set_index("kod").sort_values("goreceli", ascending=False)
    ust = df.head(n)
    pay_tablo = pd.DataFrame([
        {"Özellik": "Başta küçük ölçek (101+)", "En iyi 25": (ust["olcek"] == "küçük").mean(),
         "Tüm evren": (df["olcek"] == "küçük").mean()},
        {"Özellik": "Başta orta ölçek (31-100)", "En iyi 25": (ust["olcek"] == "orta").mean(),
         "Tüm evren": (df["olcek"] == "orta").mean()},
        {"Özellik": "Başta büyük ölçek (ilk 30)", "En iyi 25": (ust["olcek"] == "büyük").mean(),
         "Tüm evren": (df["olcek"] == "büyük").mean()},
        {"Özellik": "Başta PD/DD 1'in altında", "En iyi 25": (pd.to_numeric(ust["pddd"]) < 1).mean(),
         "Tüm evren": (pd.to_numeric(df["pddd"]) < 1).mean()},
        {"Özellik": "Dönem içinde 2+ bedelsiz (sonradan bilinir)", "En iyi 25": (ust["bedelsiz_sayisi"] >= 2).mean(),
         "Tüm evren": (df["bedelsiz_sayisi"] >= 2).mean()},
        {"Özellik": "Dönem içinde bedelli (sonradan bilinir)", "En iyi 25": (ust["bedelli_sayisi"] >= 1).mean(),
         "Tüm evren": (df["bedelli_sayisi"] >= 1).mean()},
    ])
    return ust, pay_tablo


def etiket_tablosu(kesitler: dict[pd.Timestamp, pd.DataFrame], ufuk: str = "goreceli12") -> pd.DataFrame:
    """Her etiket için sonraki dönemde BIST 100'ü yenme oranı; aynı ölçekteki diğer hisselerle kıyaslı."""
    satirlar = []
    for ad in et.ETIKETLER:
        n, yenen, kazanan, ort, kiyas_yenen, kiyas_ort, ustun = [], [], [], [], [], [], []
        for t, df in kesitler.items():
            d = df[df[ufuk].notna()] if ufuk in df else df.iloc[0:0]
            if "etiket" not in d or not len(d):
                continue
            m = d["etiket"].fillna("").str.contains(ad, regex=False)
            if m.sum() == 0:
                continue
            ayni = (d["olcek"] == "küçük" if ad.startswith("Spekülatif") else
                    d["olcek"] == "büyük" if ad in ("Kaymağı yenmiş", "Dinlenmiş büyük") else
                    pd.Series(True, index=d.index))
            gr, diger = d[m], d[ayni & ~m]
            g = pd.to_numeric(gr[ufuk])
            n.append(int(m.sum()))
            yenen.append(float((g > 0).mean()))
            kazanan.append(float((g >= (ESIK_12 if ufuk == "goreceli12" else ESIK_6)).mean()))
            ort.append(float(g.median()))
            if len(diger):
                dg = pd.to_numeric(diger[ufuk])
                kiyas_yenen.append(float((dg > 0).mean()))
                kiyas_ort.append(float(dg.median()))
                ustun.append(float(g.median()) > float(dg.median()))
        satirlar.append({"Etiket": ad, "Kohort": len(n), "Hisse/kohort": float(np.mean(n)) if n else 0.0,
                         "BIST 100'ü yenen": float(np.mean(yenen)) if yenen else np.nan,
                         "%50+ geçen": float(np.mean(kazanan)) if kazanan else np.nan,
                         "Ortanca göreceli getiri": float(np.mean(ort)) if ort else np.nan,
                         "Kıyas: aynı ölçekteki diğerleri yenen": float(np.mean(kiyas_yenen)) if kiyas_yenen else np.nan,
                         "Kıyas ortanca": float(np.mean(kiyas_ort)) if kiyas_ort else np.nan,
                         "Kıyastan iyi kohort": float(np.mean(ustun)) if ustun else np.nan})
    return pd.DataFrame(satirlar)


def etiket_md(t: pd.DataFrame) -> str:
    if t is None or not len(t):
        return "Hesaplanamadı."
    t = t.copy()
    for c in ("BIST 100'ü yenen", "%50+ geçen", "Kıyas: aynı ölçekteki diğerleri yenen", "Kıyastan iyi kohort"):
        t[c] = t[c].map(lambda v: _y(v, False))
    for c in ("Ortanca göreceli getiri", "Kıyas ortanca"):
        t[c] = t[c].map(_y)
    t["Hisse/kohort"] = t["Hisse/kohort"].map(lambda v: f"{v:.1f}")
    return t.to_markdown(index=False)


def sektor_tablosu(kesitler: dict[pd.Timestamp, pd.DataFrame]) -> pd.DataFrame:
    tum = pd.concat([df for df in kesitler.values()])
    tum = tum[tum["kazanan12"].notna()]
    g = tum.groupby("sektor").agg(gozlem=("kazanan12", "size"), kazanan=("kazanan12", lambda s: s.astype(bool).mean()))
    yil = {}
    for t, df in kesitler.items():
        d = df[df["kazanan12"].notna()]
        for s, x in d.groupby("sektor"):
            yil.setdefault(s, []).append((t, x["kazanan12"].astype(bool).mean()))
    g["en iyi kohort"] = [max(yil.get(s, [(None, 0)]), key=lambda z: z[1])[0] for s in g.index]
    g["en iyi kohort"] = g["en iyi kohort"].map(lambda v: f"{v:%m.%Y}" if v is not None else "–").astype(str)
    return g[g["gozlem"] >= 20].sort_values("kazanan", ascending=False)


# ----------------------------------------------------------------- rapor
def _y(v, isaret: bool = True) -> str:
    if v is None or (isinstance(v, float) and v != v):
        return "–"
    return f"%{v*100:+.0f}" if isaret else f"%{v*100:.0f}"


def _x(v) -> str:
    return "–" if v is None or (isinstance(v, float) and v != v) else f"{v:.2f}"


def ozellik_md(t: pd.DataFrame) -> str:
    if t is None or not len(t):
        return "Hesaplanamadı."
    t = t.copy()
    t["Kazanan oranı"] = t["Kazanan oranı"].map(lambda v: _y(v, False))
    t["Taban oran"] = t["Taban oran"].map(lambda v: _y(v, False))
    t["Kat"] = t["Kat"].map(lambda v: "–" if v != v else f"{v:.2f}x")
    t["Geri kalandan iyi kohort"] = t["Geri kalandan iyi kohort"].map(lambda v: _y(v, False))
    t["Ortanca göreceli getiri"] = t["Ortanca göreceli getiri"].map(_y)
    t["Hisse/kohort"] = t["Hisse/kohort"].map(lambda v: f"{v:.0f}")
    t["Umut verici"] = t["Umut verici"].map(lambda v: "✅" if v else "")
    return t.drop(columns=["ozellik"]).to_markdown(index=False)


def rapor(ozet: dict, ozellik12: pd.DataFrame, ozellik6: pd.DataFrame, sonradan: pd.DataFrame,
          kaymak: pd.DataFrame, buyukler: pd.DataFrame, ust25: pd.DataFrame, pay_tablo: pd.DataFrame,
          sektor: pd.DataFrame, etiket: str = "") -> str:
    umutlu = ozellik12[ozellik12["Umut verici"]] if len(ozellik12) else ozellik12
    umut_md = ("\n".join(f"- **{r['Özellik']} – {r['Grup']}**: kazanan oranı {_y(r['Kazanan oranı'], False)} "
                         f"(taban {_y(r['Taban oran'], False)}, {r['Kat']:.2f} kat), kohortların "
                         f"{_y(r['Geri kalandan iyi kohort'], False)}'inde geri kalandan iyi, kontrol {r['Kontrol (2025-26)']}"
                         for _, r in umutlu.iterrows())
               or "- Önceden sabitlenen dört ölçütün hepsini geçen özellik çıkmadı.")
    k = kaymak.copy()
    for c in ("Sonraki 12 ayda BIST 100'ü yenen", "Diğerlerinden iyi kohort"):
        if c in k:
            k[c] = k[c].map(lambda v: _y(v, False))
    for c in ("Ortanca göreceli getiri", "Diğer büyüklere göre fark"):
        if c in k:
            k[c] = k[c].map(_y)
    if "Hisse/kohort" in k:
        k["Hisse/kohort"] = k["Hisse/kohort"].map(lambda v: f"{v:.1f}")
    b = buyukler.copy()
    for c in b.columns:
        if c.startswith("Endekse") or c.startswith("FAVÖK"):
            b[c] = b[c].map(_y if c.startswith("Endekse") else (lambda v: _y(v, False)))
        elif c.startswith("PD/DD") or c.startswith("Piyasa"):
            b[c] = b[c].map(_x if c.startswith("PD/DD") else (lambda v: f"{v:,.0f}"))
    u = ust25.copy()
    u["goreceli"] = u["goreceli"].map(_y)
    u["gg12"] = u["gg12"].map(_y)
    u["fk"] = u["fk"].map(_x)
    u["pddd"] = u["pddd"].map(_x)
    u = u.rename(columns={"goreceli": "Endekse göre (dönem)", "olcek": "Ölçek (başta)", "likit100_disi": "Likit 100 dışı",
                          "fk": "F/K (başta)", "pddd": "PD/DD (başta)", "gg12": "Önceki 12 ay endekse göre",
                          "sektor": "Sektör", "bedelsiz_sayisi": "Bedelsiz (dönemde)", "bedelli_sayisi": "Bedelli (dönemde)"})
    p = pay_tablo.copy()
    for c in ("En iyi 25", "Tüm evren"):
        p[c] = p[c].map(lambda v: _y(v, False))
    s = sektor.copy()
    s["kazanan"] = s["kazanan"].map(lambda v: _y(v, False))
    s = s.rename(columns={"gozlem": "Gözlem (hisse×kohort)", "kazanan": "Kazanan oranı"})

    return f"""# BIST 100'ü yenen hisselerin ortak özellikleri ve "kaymağı yenmiş" büyükler ({date.today():%d.%m.%Y})

Bilgi amaçlıdır, yatırım tavsiyesi değildir. Canlı kurallar değişmedi. Kurallar sonuca bakılmadan önce sabitlendi
(`src/kazanan_analizi.py` başında).

## Nasıl ölçüldü

- **Kohortlar:** 06.2020-12.2024 arası her 6 ayda bir, {ozet['kohort']} kohort. Her kohortta o günkü en likit
  {N_EVREN} hisse (ortalama {ozet['evren_ort']:.0f} hisse). Kontrol: 06.2025 ve 12.2025 kohortları (keşifte kullanılmadı).
- **Kazanan:** sonraki 12 ayda BIST 100'ü en az **%50** geçen hisse (6 ay için %25). Taban oran: kohortta kazananların
  payı (12 ay ortalaması %{ozet['taban12']*100:.0f}).
- **Özellikler yalnızca o gün bilinenlerle:** fiyat ve hacim o güne kadar; bilanço o gün açıklanmış son çeyrek;
  sermaye artırımı o güne kadar gerçekleşmiş olanlar.
- **Kapsama:** bilanço verisi kohortlardaki hisselerin %{ozet['bilanco_kapsama']*100:.0f}'inde, piyasa değeri
  %{ozet['pd_kapsama']*100:.0f}'inde, sermaye artırımı geçmişi %{ozet['sermaye_kapsama']*100:.0f}'inde alınabildi.

## ⚠️ Hayatta kalma yanılgısı

Hisse listesi **bugün borsada işlem gören** şirketlerdir. 2020-2025 arasında borsadan çıkan, birleşen ya da
işlemden kaldırılan şirketler veride yok. Bu şirketler çoğunlukla kötü performans gösterdiği için:
- Kazanan oranları ve ortanca getiriler gerçekte olduğundan **iyimser** görünür.
- Özellikle **küçük ölçek** ve **zarar eden** şirketler iyimser görünür; çünkü batanlar bu gruplarda yoğunlaşır.
- Buna karşılık 2020-2025'te halka arz olanlar veride var; evren her kohortta o günkü likiditeyle seçildiği için
  "bugün endekste olanları baştan seçme" hatası yapılmadı.
Bu yüzden aşağıdaki "küçük ölçek iyi" tipi bulgular, eğer çıkarsa, gerçek etkinin **üst sınırı** sayılmalı.

## Sonuç: önceden sabitlenen ölçütleri geçen özellikler

Ölçütler: taban oranın en az {LIFT_ESIK} katı kazanan, kohortların en az %{TUTARLILIK_ESIK*100:.0f}'inde geri kalandan iyi,
grupta kohort başına en az {MIN_GRUP} hisse, iki kontrol kohortunda da ortanca getiri geri kalandan yüksek.

{umut_md}

Bu raporda yaklaşık {len(ozellik12)} grup karşılaştırıldı. Bu kadar karşılaştırmada birkaç grubun şans eseri iyi
görünmesi beklenir; bu yüzden bir özellik ancak ayrıca sabit kurallı geri testi ve 2026 kontrolünü geçerse
değerlendirilebilir.

## 1. Hareketten önceki özellikler: 12 ay ufku

"Kat" = grubun kazanan oranı / taban oran. 1'in üstü, o gruptan kazanan çıkma ihtimalinin ortalamadan yüksek olduğunu
gösterir. "Geri kalandan iyi kohort": grubun, aynı özelliğin diğer gruplarından daha çok kazanan çıkardığı
kohortların payı (tek bir iyi yılın ortalamayı çekmesini ayırt eder).

{ozellik_md(ozellik12)}

## 2. Aynı özellikler: 6 ay ufku (kazanan: endeksi %25 geçen)

{ozellik_md(ozellik6)}

## 3. Kısmen sonradan bilinen: bedelsiz beklentisi

Bedelsiz kararı çoğu zaman genel kurul ya da yönetim kurulu kararıyla aylar önce duyurulur, ama hangi hissenin
ne zaman yapacağı kohort tarihinde kesin bilinmez. Bu yüzden aday sayılmaz, yalnızca bağlam içindir.

{ozellik_md(sonradan)}

## 4. "Kaymağı yenmiş" büyükler: geçmişte çok kazandırmış büyük şirketler sonra ne yaptı?

Her kohortta piyasa değerine göre en büyük {N_BUYUK} hisse içinde. Ölçü: sonraki 12 ayda BIST 100'e göre getiri.

{k.to_markdown(index=False) if len(k) else "Hesaplanamadı."}

### Bugünün en büyük {N_BUYUK} şirketi: önce ve sonra

{b.to_markdown(index=False) if len(b) else "Hesaplanamadı."}

## 5. Sonradan bakış: 2020 başında likit {N_EVREN}'de olup 2025 sonuna kadar endeksi en çok geçen 25 hisse

Bu bölüm kazananı bilerek geriye bakar; "bunlar neden kazandı" sorusuna betimleme olarak cevap verir ama kural
üretmek için kullanılmaz. Bugün işlem görmeyen şirketler yine yok.

{u.to_markdown() if len(u) else "Hesaplanamadı."}

{p.to_markdown(index=False) if len(p) else ""}

## 6. Sektörler (sonradan bakış)

Hangi sektörün öne çıkacağı önceden bilinmez; tablo yalnızca bağlam içindir. Sektör momentumu ayrıca
`sektor_testi` raporunda test edildi ve 2026 kontrolünü geçemedi. Sektör: bugünkü BIST sektör endeksi üyeliği.

{s.to_markdown() if len(s) else "Hesaplanamadı."}

{etiket}

## Test edilemeyenler

- **İhracat payı:** şirket bazında yurt dışı satış payı geçmişi ücretsiz kaynakta yok.
- **Yabancı payı değişimi:** geçmiş veri yok.
- **Temettü:** hisse başı temettü geçmişi bedelsizlere göre güvenilir düzeltilemiyor; temettü verimi kuralı
  `fikir_testi` raporunda ayrıca test edildi (geçmedi).
- **Halka açıklık oranı, ortaklık yapısı, haber/tema (yapay zekâ, savunma vb.):** geçmiş veri yok.
- Bankalar ve finans şirketlerinin bilanço kalemleri farklı olduğu için marj ve borç özellikleri çoğunlukla boş.
"""


# ----------------------------------------------------------------- ana akış
def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    import borsapy as bp

    from src import evren, veri

    bugun = pd.Timestamp(date.today())
    kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    print(f"[bilgi] XUTUM: {len(kodlar)} hisse", file=sys.stderr)

    def fiyat(kod):
        try:
            g = veri.fiyat_gecmisi(kod, "10y")
            return kod, g if len(g) > 60 else None
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=6) as h:
        gunluk = {k: g for k, g in h.map(fiyat, kodlar) if g is not None}
    endeks_g = veri.endeks_gecmisi("XU100", "10y")
    veri_basi = min(g.index[0] for g in gunluk.values())
    sektor = evren.sektor_haritasi()

    def sermaye(kod):
        try:
            return kod, sermaye_olaylari(bp.Ticker(kod).splits)
        except Exception as e:
            print(f"[uyari] {kod} sermaye: {e}", file=sys.stderr)
            return kod, None

    with ThreadPoolExecutor(max_workers=6) as h:
        olaylar = {k: o for k, o in h.map(sermaye, list(gunluk)) if o is not None}

    def pay_sayisi(kod):
        o = olaylar.get(kod)
        if o is not None and len(o) and o["sermaye"].notna().any():
            return kod, float(o["sermaye"].dropna().iloc[-1])  # nominal 1 TL: sermaye = pay sayısı
        try:
            m = bp.Ticker(kod).info.get("marketCap")
            return kod, (m / float(gunluk[kod]["Close"].iloc[-1])) if m else np.nan
        except Exception:
            return kod, np.nan

    with ThreadPoolExecutor(max_workers=6) as h:
        pay = dict(h.map(pay_sayisi, list(gunluk)))

    # Bilanço: herhangi bir kohortta likit 250'ye girebilecek hisseler
    tum_tarihler = KOHORTLAR + KONTROL + [pd.Timestamp("2020-01-02")]
    adaylar: set[str] = set()
    for t in tum_tarihler:
        tutar = {}
        for k, g in gunluk.items():
            gg = g[g.index <= t].tail(126)
            if len(gg) >= 60:
                tutar[k] = float((gg["Close"] * gg["Volume"]).mean())
        adaylar |= set(sorted(tutar, key=lambda k: -np.nan_to_num(tutar[k]))[:N_EVREN])
    son = tt.aciklanmis_son_ceyrek(bugun.date())
    ceyrekler, (y, c) = [], (2016, 1)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    with ThreadPoolExecutor(max_workers=6) as h:
        mali = dict(zip(adaylar, h.map(lambda k: tt.mali_veri(k, ceyrekler), adaylar)))

    def kes(t):
        return kesit(t, gunluk, endeks_g, olaylar, pay, mali, veri_basi, sektor)

    kesitler = {t: kes(t) for t in KOHORTLAR}
    kontrol = {t: kes(t) for t in KONTROL}
    for t, df in {**kesitler, **kontrol}.items():
        print(f"[bilgi] {t.date()}: {len(df)} hisse, F/K dolu %{df['fk'].notna().mean()*100:.0f}, "
              f"PD dolu %{df['piyasa_degeri'].notna().mean()*100:.0f}, 12a kazanan %{df['kazanan12'].dropna().astype(float).mean()*100:.0f}",
              file=sys.stderr)
    tum = pd.concat(kesitler.values())
    ozet = {"kohort": len(kesitler), "evren_ort": float(np.mean([len(d) for d in kesitler.values()])),
            "taban12": float(tum["kazanan12"].dropna().astype(float).mean()),
            "bilanco_kapsama": float(tum["roe"].notna().mean()),
            "pd_kapsama": float(tum["piyasa_degeri"].notna().mean()),
            "sermaye_kapsama": float(np.mean([k in olaylar for k in tum.index]))}
    oz12 = ozellik_tablosu(kesitler, kontrol)
    oz6 = ozellik_tablosu(kesitler, kontrol, hedef="kazanan6", getiri="goreceli6")
    sonradan = ozellik_tablosu(kesitler, kontrol, {k: (v, "ikili") for k, v in SONRADAN.items()})
    kaymak = kaymak_tablosu(kesitler)
    buyukler = buyukler_bugun(gunluk, endeks_g["Close"], pay, olaylar, mali, pd.Timestamp("2023-12-29"), bugun)
    bas = kes(pd.Timestamp("2020-01-02"))
    simdi = kes(bugun)
    bugun_etiketleri = "\n".join(
        f"- **{kod}** ({r['etiket']}): " + " ".join(et.aciklama(x, r.to_dict()) for x in r["etiket"].split(", "))
        for kod, r in simdi[simdi["etiket"] != ""].sort_values("olcek_sira").iterrows()) or "Etiketli hisse yok."
    ust25, pay_tablo = donem_kazananlari(bas, gunluk, endeks_g["Close"], pd.Timestamp("2025-12-31"), olaylar)
    etiket_bolumu = (
        "## 7. Bilgi etiketleri: geçmişte sonraki 12 ve 6 ay\n\n"
        "Tanımlar `src/etiketler.py` başında; eşikler bu tabloya bakılmadan önce sabitlendi. Etiketler skora girmez. "
        "Kıyas: büyük etiketler için diğer büyük 30, spekülatif için diğer küçük (101+) hisseler, değer tuzağı ve "
        "bilanço sürprizi için evrendeki diğer tüm hisseler. Bilanço verisi hisselerin yalnızca bir kısmında var; "
        "değer tuzağı ve bilanço sürprizi satırları bu yüzden daha az kohorta dayanır.\n\n"
        "### 12 ay (keşif kohortları 2020-2024)\n\n" + etiket_md(etiket_tablosu(kesitler)) + "\n\n"
        "### 6 ay (keşif kohortları 2020-2024)\n\n" + etiket_md(etiket_tablosu(kesitler, "goreceli6")) + "\n\n"
        "### Kontrol kohortları (06.2025 ve 12.2025)\n\n" + etiket_md(etiket_tablosu(kontrol)) + "\n\n"
        "### Bugünkü etiketler\n\n" + bugun_etiketleri + "\n")
    metin = rapor(ozet, oz12, oz6, sonradan, kaymak, buyukler, ust25, pay_tablo, sektor_tablosu(kesitler), etiket_bolumu)
    yol = KOK / "raporlar" / f"kazanan_analizi_{date.today().isoformat()}.md"
    yol.write_text(metin, encoding="utf-8")
    # Ham kesitler (sonraki yorum için): yalnızca rapor klasörüne, ortak veri arşivine değil
    pd.concat([*kesitler.values(), *kontrol.values()]).to_csv(
        KOK / "raporlar" / f"kazanan_kesitler_{date.today().isoformat()}.csv")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
