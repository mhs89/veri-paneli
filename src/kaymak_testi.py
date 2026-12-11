"""Kaymağı yenmeden önce yakalamak: büyük yükselişlerden 1-6 ay önce görünen sinyaller ve kâr alma zamanı
(10 Ara 2026, kullanıcı isteği). Yalnızca bilgi; canlı kuralları DEĞİŞTİRMEZ.

Soru 1: 12 ayda BIST 100'ü en az 2 kat geçen ("kaymağı yenen") hisseler, yükselişten önce o gün bilinebilen bir
sinyalle ayırt edilebiliyor muydu? Kazananlarda sık görünen bir sinyal kaybedenlerde de sık görünüyorsa işe yaramaz.
Soru 2: Hisseyi illa 12 ay tutmak yerine kâr alma kurallarıyla çıkmak (stop yok) daha mı iyi?

Ön kayıt: config/on_kayit.yaml, kaymak_testi, 10.12.2026. Sabitler aşağıda; sonuçtan sonra değiştirilmez.

    python -m src.kaymak_testi   -> raporlar/kaymak_testi_<tarih>.md, data/kaymak_izleme.csv
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "kaymak_testi"

# ----------------------------------------------------------------- sabitler (ön kayıt)
ILK_KESIT = pd.Timestamp("2006-01-01")
GELISTIRME_BITIS = pd.Timestamp("2025-12-31")
BILANCO_BAS = pd.Timestamp("2018-01-01")
N_EVREN = 250
MIN_HAFTA = 52
KAYMAK_KAT = 2.0          # (1+r)/(1+r_endeks) >= 2
KAYBEDEN_KAT = 0.7        # (1+r)/(1+r_endeks) <= 0.7
H6, H12 = 26, 52
N_SECIM = 10
RASTGELE_ADET = 500
TOHUM = 13
YARILAR = (("2006-2015", "2006-01-01", "2015-12-31"), ("2016-2024", "2016-01-01", "2024-12-31"))

# Umut verici sinyal ölçütü
KAT_ESIK, AYIRT_ESIK, YIL_ESIK, YARI_ESIK, MIN_AYLIK = 1.5, 1.3, 0.70, 1.2, 5

# Çıkış kuralları
KONTROL_HAFTA = 4
KAR_AL_FARK = 0.20        # Ea: TÜFE'yi ve BIST 100'ü 20'şer puan geçti
SONME_FARK = 0.10         # Ec: TÜFE'nin 10 puan üstündeyken
SONME_ORT, SONME_HACIM_KISA, SONME_HACIM_UZUN = 10, 4, 26

FIYAT_SINYALLERI = {
    "hacim": "Hacim patlaması (13h işlem tutarı, önceki 52h ortalamasının 2 katı)",
    "dipten": "Dipten çıkış (son 26h'te 2y zirvesinden %40+ aşağıdaydı, şimdi dibin %25+ üstünde)",
    "zirve": "2 yıllık zirve kırılımı",
    "erken": "Erken dönüş (13h göreceli güç üst %20, 52h göreceli güç alt yarı)",
    "sikisma": "Sıkışma (13h oynaklık, 52h oynaklığın 0.6'sı altında)",
    "sektor": "Sektör dönüşü (sektör 26h gücü şimdi üst üçte bir, 13h önce alt yarı)",
}
BILANCO_SINYALLERI = {
    "zarardan_kara": "Zarardan kâra geçiş (son 12 ay net kâr)",
    "kar_sicramasi": "Kâr sıçraması (son 12 ay net kâr yıllık 2 kat)",
    "surpriz": "Bilanço sürprizi (çeyrek net kâr geçen yılın ve son 4 çeyreğin belirgin üstünde)",
    "marj": "Marj artışı (FAVÖK marjı yıllık +5 puan)",
    "reel_satis": "Reel satış büyümesi (yıllık, TÜFE üstü %20+)",
}
BIRLESIK = "birlesik"
SINYALLER = {**FIYAT_SINYALLERI, **BILANCO_SINYALLERI,
             BIRLESIK: "Birleşik: fiyat/hacim sinyallerinden en az 2'si"}
CIKISLAR_ACIKLAMA = {
    "E12": "Sabit 12 ay tut",
    "E6": "Sabit 6 ay tut",
    "Ea": "Kâr al: TÜFE'yi ve BIST 100'ü 20'şer puan geçince sat",
    "Eb": "Kâr al, ama bilanço güçlüyse tut (2018+)",
    "Ec": "İlgi sönünce çık: kârdayken 10h ortalama altı ve hacim düşüşü",
}


# ----------------------------------------------------------------- matrisler ve fiyat sinyalleri (saf)
def matrisler(fiyatlar: dict[str, pd.DataFrame], tarihler: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    def m(sutun, varsayilan=np.nan):
        return pd.DataFrame({k: (v[sutun] if sutun in v else pd.Series(varsayilan, index=v.index))
                             for k, v in fiyatlar.items()}).reindex(tarihler)
    K = m("Close")
    return {"K": K, "A": m("Open"), "T": K * m("Volume"), "Y": m("Yayilim", 0.0)}


def ay_sonlari(tarihler: pd.DatetimeIndex, bas, bit) -> list[pd.Timestamp]:
    s = pd.Series(tarihler, index=tarihler)
    s = s[(s >= pd.Timestamp(bas)) & (s <= pd.Timestamp(bit))]
    return list(s.groupby([s.index.year, s.index.month]).max())


def sektor_gucu(K: pd.DataFrame, E: pd.Series, sektor: dict, hafta: int = 26, en_az: int = 3) -> pd.DataFrame:
    """Hafta x sektör: üyelerin endekse göre `hafta` haftalık getirisinin ortancası (en az `en_az` üye)."""
    rel = (K / K.shift(hafta)).div(E / E.shift(hafta), axis=0) - 1
    gruplar: dict[str, list[str]] = {}
    for k in K.columns:
        s = sektor.get(k)
        if s:
            gruplar.setdefault(s, []).append(k)
    out = {}
    for s, kodlar in gruplar.items():
        r = rel[kodlar]
        out[s] = r.median(axis=1).where(r.notna().sum(axis=1) >= en_az)
    return pd.DataFrame(out, index=K.index)


def fiyat_sinyalleri(M: dict, E: pd.Series, sektor: dict | None = None) -> dict[str, pd.DataFrame]:
    """Hafta x hisse işaretleri (yalnızca o haftaya kadarki veriyle). 'erken' sıralama gerektirdiği için burada
    ham göreceli güçler döner (rel13, rel52); işaret kesitte evren içinde konur."""
    K, T = M["K"], M["T"]
    Kf = K.ffill(limit=4)
    out = {}
    t13 = T.rolling(13, min_periods=10).mean()
    t52 = T.shift(13).rolling(52, min_periods=40).mean()
    out["hacim"] = t13 >= 2 * t52
    dd = Kf / Kf.rolling(104, min_periods=52).max() - 1
    out["dipten"] = (dd.rolling(26, min_periods=13).min() <= -0.40) & (Kf >= 1.25 * Kf.rolling(26, min_periods=13).min())
    out["zirve"] = Kf >= Kf.shift(1).rolling(103, min_periods=78).max()
    r = np.log(Kf / Kf.shift(1))
    out["sikisma"] = r.rolling(13, min_periods=10).std() <= 0.6 * r.rolling(52, min_periods=40).std()
    out["rel13"] = (Kf / Kf.shift(13)).div(E / E.shift(13), axis=0) - 1
    out["rel52"] = (Kf / Kf.shift(52)).div(E / E.shift(52), axis=0) - 1
    if sektor:
        sg = sektor_gucu(Kf, E, sektor)
        sira = sg.rank(axis=1, pct=True)
        donen = (sira >= 2 / 3) & (sira.shift(13) <= 0.5)
        sut = {k: donen[sektor[k]] if sektor.get(k) in donen else pd.Series(False, index=K.index) for k in K.columns}
        out["sektor"] = pd.DataFrame(sut, index=K.index)
    else:
        out["sektor"] = pd.DataFrame(False, index=K.index, columns=K.columns)
    # ilgi sönmesi (çıkış kuralı Ec için)
    out["ort10"] = Kf.rolling(SONME_ORT, min_periods=SONME_ORT).mean()
    out["hacim_dusuk"] = (T.rolling(SONME_HACIM_KISA, min_periods=3).mean()
                          < T.rolling(SONME_HACIM_UZUN, min_periods=13).mean())
    return out


def evren_sec(K: pd.DataFrame, T: pd.DataFrame, t: pd.Timestamp, n: int = N_EVREN, min_hafta: int = MIN_HAFTA,
              cikislar: dict | None = None) -> list[str]:
    gecmis = K.loc[:t]
    dolu = gecmis.notna().sum()
    son = gecmis.iloc[-1]
    uygun = dolu[(dolu >= min_hafta) & son.notna()].index
    if cikislar:
        uygun = [k for k in uygun if not (k in cikislar and cikislar[k] is not None and pd.Timestamp(cikislar[k]) <= t)]
    tutar = T.loc[:t, list(uygun)].tail(26).mean()
    return list(tutar.dropna().sort_values(ascending=False).head(n).index)


# ----------------------------------------------------------------- ileri getiriler (saf)
def ileri_getiriler(M: dict, hafta: int, cikislar: dict | None = None, komisyon: float = 0.0) -> pd.DataFrame:
    from src.sinyal_testi import getiri_matrisi

    return getiri_matrisi(M["A"], M["K"], hafta, 0.0, M["Y"], cikislar) - 2 * komisyon


# ----------------------------------------------------------------- bilanço sinyalleri
class Bilanco:
    """Kod + açıklanmış son çeyrek -> bilanço sinyalleri ve reel büyüme (önbellekli)."""

    def __init__(self, mali: dict[str, dict], tufe_yillik: pd.Series | None = None):
        self.mali, self.tufe_y, self._on = mali, tufe_yillik, {}

    def _tufe(self, t: pd.Timestamp) -> float | None:
        if self.tufe_y is None:
            return None
        s = self.tufe_y[self.tufe_y.index <= t].dropna()
        return float(s.iloc[-1]) if len(s) else None

    def sinyaller(self, kod: str, t: pd.Timestamp) -> dict:
        from src import etiketler as et
        from src import temel_test as tt

        v = self.mali.get(kod)
        if not v or t < BILANCO_BAS:
            return {}
        yc = tt.aciklanmis_son_ceyrek(t.date())
        anahtar = (kod, yc)
        if anahtar in self._on:
            return self._on[anahtar]
        y, c = yc
        y0, c0 = tt.onceki(y, c, 4)
        net, net0 = tt.ttm(v, "net", y, c), tt.ttm(v, "net", y0, c0)
        s, s0 = tt.ttm(v, "satis", y, c), tt.ttm(v, "satis", y0, c0)
        g = tt.gostergeler(v, y, c, None)
        tufe = self._tufe(t)
        try:
            surpriz = et.bilanco_surprizi(v, y, c)[0]
        except Exception:
            surpriz = None
        marj = g.get("favok_marj_degisim")
        d = {
            "zarardan_kara": None if net is None or net0 is None else bool(net > 0 and net0 <= 0),
            "kar_sicramasi": None if net is None or net0 is None else bool(net > 0 and net0 > 0 and net >= 2 * net0),
            "surpriz": surpriz,
            "marj": None if marj is None else bool(marj >= 0.05),
            "reel_satis": (None if not s or not s0 or s0 <= 0 or tufe is None
                           else bool((s / s0) / (1 + tufe) - 1 >= 0.20)),
            "guclu": self._guclu(v, y, c),
        }
        self._on[anahtar] = d
        return d

    @staticmethod
    def _guclu(v: dict, y: int, c: int) -> bool | None:
        """Eb için: reel TTM net kâr VE reel TTM faaliyet kârı bir yıl öncesine göre büyüyor."""
        from src import temel_test as tt
        from src import tms29

        y0, c0 = tt.onceki(y, c, 4)
        k = tms29.carpan((y, c), (y0, c0))
        sonuc = []
        for kalem in ("net", "faaliyet"):
            a, b = tt.ttm(v, kalem, y, c), tt.ttm(v, kalem, y0, c0)
            if a is None or b is None or k is None:
                return None
            sonuc.append(a > 0 and a > b * k)
        return bool(all(sonuc))


# ----------------------------------------------------------------- kesitler
def kesitler(M: dict, E: pd.Series, sinyal: dict, tarihler: list[pd.Timestamp], ileri6: pd.DataFrame,
             ileri12: pd.DataFrame, bilanco: Bilanco | None = None, cikislar: dict | None = None,
             n: int = N_EVREN) -> pd.DataFrame:
    """Uzun tablo: (tarih, kod) başına sinyaller, ileri getiriler ve etiketler."""
    idx = M["K"].index
    satirlar = []
    for t in tarihler:
        ev = evren_sec(M["K"], M["T"], t, n, cikislar=cikislar)
        if len(ev) < 20:
            continue
        i = idx.get_loc(t)
        e12 = float(E.iloc[i + H12] / E.iloc[i] - 1) if i + H12 < len(idx) else np.nan
        e6 = float(E.iloc[i + H6] / E.iloc[i] - 1) if i + H6 < len(idx) else np.nan
        rel13 = sinyal["rel13"].loc[t, ev]
        rel52 = sinyal["rel52"].loc[t, ev]
        erken = (rel13.rank(pct=True) >= 0.8) & (rel52.rank(pct=True) <= 0.5)
        df = pd.DataFrame(index=pd.Index(ev, name="kod"))
        df["tarih"] = t
        df["likit_sira"] = np.arange(1, len(ev) + 1)
        for s in ("hacim", "dipten", "zirve", "sikisma", "sektor"):
            df[s] = sinyal[s].loc[t, ev].fillna(False).astype(bool).to_numpy()
        df["erken"] = erken.fillna(False).astype(bool).to_numpy()
        df["fiyat_sayisi"] = df[list(FIYAT_SINYALLERI)].sum(axis=1)
        df[BIRLESIK] = df["fiyat_sayisi"] >= 2
        for s in BILANCO_SINYALLERI:
            df[s] = None
        if bilanco is not None and t >= BILANCO_BAS:
            for kod in ev:
                b = bilanco.sinyaller(kod, t)
                for s in BILANCO_SINYALLERI:
                    df.at[kod, s] = b.get(s)
        df["g6"] = ileri6.loc[t, ev].to_numpy()
        df["g12"] = ileri12.loc[t, ev].to_numpy()
        df["e6"], df["e12"] = e6, e12
        satirlar.append(df.reset_index())
    if not satirlar:
        return pd.DataFrame()
    d = pd.concat(satirlar, ignore_index=True)
    kat = (1 + d["g12"]) / (1 + d["e12"])
    d["kat12"] = kat
    d["kaymak"] = (kat >= KAYMAK_KAT).where(kat.notna())
    d["kaybeden"] = (kat <= KAYBEDEN_KAT).where(kat.notna())
    return d


def son6_ekle(d: pd.DataFrame, sinyaller=None, ay: int = 6) -> pd.DataFrame:
    """Her sinyal için '<ad>_6a': aynı hisse son `ay` ay sonu kesitinin (bugün dahil) herhangi birinde sinyal verdi."""
    sinyaller = list(sinyaller or SINYALLER)
    d = d.sort_values(["kod", "tarih"]).copy()
    tarihler = sorted(d["tarih"].unique())
    sira = {t: i for i, t in enumerate(tarihler)}
    d["_s"] = d["tarih"].map(sira)
    for s in sinyaller:
        x = d[["kod", "_s", s]].copy()
        x[s] = x[s].map(lambda v: 1.0 if v is True or v == 1 else (0.0 if v is False or v == 0 else np.nan))
        piv = x.pivot_table(index="_s", columns="kod", values=s, aggfunc="max")
        piv = piv.reindex(range(len(tarihler)))
        m = piv.rolling(ay, min_periods=1).max()
        uzun = m.stack().rename(f"{s}_6a").reset_index()
        d = d.merge(uzun, on=["_s", "kod"], how="left")
        d[f"{s}_6a"] = d[f"{s}_6a"].map(lambda v: None if pd.isna(v) else bool(v >= 1))
    return d.drop(columns="_s").sort_values(["tarih", "likit_sira"]).reset_index(drop=True)


# ----------------------------------------------------------------- profil (saf)
def _bool(s: pd.Series) -> pd.Series:
    return s.map(lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else bool(v))


def profil_satiri(d: pd.DataFrame, sutun: str) -> dict:
    x = d[d["kaymak"].notna()].copy()
    x["_s"] = _bool(x[sutun])
    x = x[x["_s"].notna()]
    if not len(x):
        return {}
    x["_s"] = x["_s"].astype(bool)
    k, l = x["kaymak"].astype(bool), x["kaybeden"].astype(bool)
    taban = k.mean()
    p_k = x.loc[k, "_s"].mean() if k.any() else np.nan
    p_l = x.loc[l, "_s"].mean() if l.any() else np.nan
    p_all = x["_s"].mean()
    oran_s = k[x["_s"]].mean() if x["_s"].any() else np.nan
    oran_d = k[~x["_s"]].mean() if (~x["_s"]).any() else np.nan

    def kat(y):
        tb = y["kaymak"].astype(bool).mean()
        s = y[y["_s"]]
        return float(s["kaymak"].astype(bool).mean() / tb) if len(s) and tb > 0 else np.nan

    yillar = []
    for _, y in x.groupby(x["tarih"].dt.year):
        s, ns = y[y["_s"]], y[~y["_s"]]
        if len(s) and len(ns):
            yillar.append(s["kaymak"].astype(bool).mean() > ns["kaymak"].astype(bool).mean())
    yarilar = {}
    for ad, a, b in YARILAR:
        y = x[(x["tarih"] >= a) & (x["tarih"] <= b)]
        yarilar[ad] = kat(y) if len(y) else np.nan
    aylik = x.groupby("tarih")["_s"].sum().mean()
    g = x["kat12"] - 1
    return {
        "gozlem": int(len(x)), "ay": int(x["tarih"].nunique()), "aylik_sinyal": float(aylik),
        "taban": float(taban), "sinyalde_kaymak": float(oran_s), "kat": float(oran_s / taban) if taban > 0 else np.nan,
        "kazananda": float(p_k), "kaybedende": float(p_l), "genelde": float(p_all),
        "ayirt": float(p_k / p_l) if p_l and p_l > 0 else np.nan,
        "yil_tutarlilik": float(np.mean(yillar)) if yillar else np.nan, "yil_sayisi": len(yillar),
        "yarilar": yarilar,
        "ortanca_sinyal": float(g[x["_s"]].median()) if x["_s"].any() else np.nan,
        "ortanca_diger": float(g[~x["_s"]].median()) if (~x["_s"]).any() else np.nan,
        "sinyalsiz_kaymak": float(oran_d),
    }


def umut_verici(p: dict) -> bool:
    if not p:
        return False
    yari = [v for v in p["yarilar"].values() if v == v]
    return bool(p["kat"] >= KAT_ESIK and p["ayirt"] >= AYIRT_ESIK and p["yil_tutarlilik"] >= YIL_ESIK
                and len(yari) == len(YARILAR) and min(yari) >= YARI_ESIK and p["aylik_sinyal"] >= MIN_AYLIK)


def makro_tablosu(d: pd.DataFrame, E: pd.Series, enflasyon: pd.Series | None) -> pd.DataFrame:
    """Ay düzeyinde: tetikleyici varken ve yokken evrenin kaymak oranı ve ortanca 12 ay göreceli getirisi."""
    x = d[d["kaymak"].notna()]
    ay = x.groupby("tarih").agg(kaymak=("kaymak", lambda s: s.astype(bool).mean()),
                                ortanca=("kat12", lambda s: s.median() - 1))
    tet = {}
    dip = E <= 0.75 * E.rolling(52, min_periods=40).max()
    tet["BIST 100 zirveden %25+ aşağıda"] = dip.reindex(ay.index).fillna(False)
    if enflasyon is not None:
        e = enflasyon.reindex(E.index).ffill()
        yy = e / e.shift(52) - 1
        tet["Yıllık enflasyon 6 ayda 5+ puan düştü"] = (yy <= yy.shift(26) - 0.05).reindex(ay.index).fillna(False)
    satir = []
    for ad, m in tet.items():
        m = m.astype(bool)
        satir.append({"Tetikleyici": ad, "Ay (var)": int(m.sum()),
                      "Kaymak oranı (var)": ay.loc[m, "kaymak"].mean() if m.any() else np.nan,
                      "Kaymak oranı (yok)": ay.loc[~m, "kaymak"].mean() if (~m).any() else np.nan,
                      "Ortanca göreceli 12 ay (var)": ay.loc[m, "ortanca"].mean() if m.any() else np.nan,
                      "Ortanca göreceli 12 ay (yok)": ay.loc[~m, "ortanca"].mean() if (~m).any() else np.nan})
    return pd.DataFrame(satir)


# ----------------------------------------------------------------- ticaret testi (saf)
def secimler(d: pd.DataFrame, sutun: str, n: int = N_SECIM) -> dict[pd.Timestamp, list[str]]:
    out = {}
    for t, g in d.groupby("tarih"):
        s = _bool(g[sutun])
        g = g[s.fillna(False).astype(bool)]
        if len(g):
            out[t] = list(g.sort_values(["fiyat_sayisi", "likit_sira"], ascending=[False, True])["kod"].head(n))
    return out


def rastgele_k(secim: dict, evren: dict, adet: int = RASTGELE_ADET, tohum: int = TOHUM) -> dict | None:
    """secim: tarih -> seçilenlerin getirileri (dizi); evren: tarih -> evrenin getirileri. Her tarihte aynı SAYIDA
    rastgele hisse. Ölçüt: tarihler üzerinden ortalama portföy getirisi."""
    rng = np.random.default_rng(tohum)
    toplam, strat, n = np.zeros(adet), [], 0
    for t, s in secim.items():
        s = np.asarray([v for v in s if v == v], dtype=float)
        r = np.asarray(pd.to_numeric(pd.Series(evren.get(t, [])), errors="coerce").dropna(), dtype=float)
        k = len(s)
        if k == 0 or len(r) < k + 2:
            continue
        idx = rng.random((adet, len(r))).argsort(axis=1)[:, :k]
        toplam += r[idx].mean(axis=1)
        strat.append(s.mean())
        n += 1
    if not n:
        return None
    rast = toplam / n
    st = float(np.mean(strat))
    return {"donem": n, "strateji": st, "rastgele_medyan": float(np.median(rast)),
            "rastgele_p90": float(np.quantile(rast, 0.9)), "yuzdelik": float((rast < st).mean()),
            "gecti": bool((rast < st).mean() >= 0.9), "adet": adet}


def kaydirmali_kiyas(sg: dict, ev: dict, ay_adim: int, adet: int = RASTGELE_ADET) -> dict | None:
    """Ardışık aylarda tutulan pozisyonlar örtüştüğü için (aynı hisse ay ay yeniden seçilir) her ayı ayrı saymak
    şansı olduğundan küçük gösterir. Bu yüzden kıyas çakışmayan tarihlerle yapılır: ay_adim aylık her başlangıç
    kayışı (ör. 12 ay ufkunda yalnız Ocaklar, yalnız Şubatlar...) ayrı sınanır; sonuç yüzdeliklerin ORTANCASI.
    Ortalama getiri tüm aylardan."""
    tum = rastgele_k(sg, ev, adet)
    if not tum:
        return None
    yuzde = []
    for k in range(ay_adim):
        alt = {t: v for t, v in sg.items() if (t.year * 12 + t.month) % ay_adim == k}
        r = rastgele_k(alt, ev, adet, tohum=TOHUM + k)
        if r and r["donem"] >= 5:
            yuzde.append(r["yuzdelik"])
    if not yuzde:
        return None
    y = float(np.median(yuzde))
    return {**tum, "yuzdelik": y, "gecti": bool(y >= 0.9), "kayis": len(yuzde),
            "donem": int(tum["donem"] / ay_adim)}


def ticaret_testi(d: pd.DataFrame, sutun: str, adet: int = RASTGELE_ADET) -> dict:
    sec = secimler(d, sutun)
    out = {"aylik_secim": float(np.mean([len(v) for v in sec.values()])) if sec else 0.0}
    for ad, col, adim in (("6 ay", "g6", 6), ("12 ay", "g12", 12)):
        sg, ev = {}, {}
        for t, g in d.groupby("tarih"):
            if t not in sec:
                continue
            gg = g.set_index("kod")[col]
            if gg.notna().sum() < 20:
                continue
            sg[t] = gg.reindex(sec[t]).to_numpy(dtype=float)
            ev[t] = gg.dropna().to_numpy(dtype=float)
        out[ad] = kaydirmali_kiyas(sg, ev, adim, adet)
    return out


def dsr_6ay(d: pd.DataFrame, sutun: str, enf: pd.Series | None) -> np.ndarray:
    """Çakışmayan 6 aylık dönemler (Ocak ve Temmuz kesitleri): seçimin 6 ay getirisi − TÜFE."""
    sec = secimler(d, sutun)
    x = []
    for t, g in d.groupby("tarih"):
        if t.month not in (1, 7) or t not in sec or enf is None:
            continue
        r = g.set_index("kod")["g6"].reindex(sec[t]).dropna()
        e = _enf_degisim(enf, t, H6)
        if len(r) and e == e:
            x.append(float(r.mean() - e))
    return np.asarray(x)


def _enf_degisim(enf: pd.Series, t: pd.Timestamp, hafta: int) -> float:
    i = enf.index.get_indexer([t], method="ffill")[0]
    if i < 0 or i + hafta >= len(enf):
        return np.nan
    return float(enf.iloc[i + hafta] / enf.iloc[i] - 1)


# ----------------------------------------------------------------- çıkış kuralları (saf)
def pozisyon_yolu(M: dict, kod: str, i: int, cikislar: dict | None = None, ayrilis: float = -0.30,
                  komisyon: float = 0.0) -> np.ndarray | None:
    """Karar haftası i; ertesi hafta açılışında alım. Dönüş: w=0..52 için (w=0 alım anı) değer / alım tutarı,
    satış maliyeti düşülmemiş. Borsadan çıkan pay son fiyatından ayrılış kaybıyla sabit kalır."""
    K, A, Y = M["K"], M["A"], M["Y"]
    idx = K.index
    if i + H12 >= len(idx):
        return None
    al = A[kod].iloc[i + 1]
    if not (al == al) or al <= 0:
        al = K[kod].iloc[i + 1]
    if not (al == al) or al <= 0:
        return None
    y = Y[kod].iloc[i + 1] if kod in Y else 0.0
    al = al * (1 + (y if y == y else 0.0) / 2) * (1 + komisyon)
    k = K[kod].iloc[i + 1: i + H12 + 1].ffill()
    son = (cikislar or {}).get(kod)
    if son is not None:
        cik = k.index > pd.Timestamp(son)
        if cik.any():
            onceki = k[~cik]
            k = k.copy()
            k[cik] = (onceki.iloc[-1] if len(onceki) else np.nan) * (1 + ayrilis)
    v = (k / al).to_numpy(dtype=float)
    if np.isnan(v).all():
        return None
    v = pd.Series(v).ffill().bfill().to_numpy()
    return np.concatenate([[1.0], v])


def cikis_haftasi(kural: str, yol: np.ndarray, enf_yol: np.ndarray, end_yol: np.ndarray,
                  ort_alti: np.ndarray | None = None, hacim_dusuk: np.ndarray | None = None,
                  guclu: list | None = None) -> int:
    """Kuralın çıkış haftası (1..52). enf_yol/end_yol: w=0..52 kümülatif TÜFE ve BIST 100 (1'den başlar).
    ort_alti, hacim_dusuk: w=0..52 bool. guclu: w -> o hafta son bilanço güçlü mü (None = bilinmiyor)."""
    if kural == "E12":
        return H12
    if kural == "E6":
        return H6
    for w in range(1, H12):
        g, e, b = yol[w] - 1, enf_yol[w] - 1, end_yol[w] - 1
        if kural in ("Ea", "Eb") and w % KONTROL_HAFTA == 0:
            if g >= e + KAR_AL_FARK and g >= b + KAR_AL_FARK:
                if kural == "Eb" and guclu is not None and guclu[w] is True:
                    continue
                return w
        if kural == "Ec" and w >= KONTROL_HAFTA and ort_alti is not None and hacim_dusuk is not None:
            if g >= e + SONME_FARK and ort_alti[w] and hacim_dusuk[w]:
                return w
    return H12


def kalan_fon(nakit: pd.Series | None, enf: pd.Series | None, t0: pd.Timestamp, t1: pd.Timestamp) -> float:
    """Katılım fonunun t0->t1 getirisi çarpanı; fon o tarihte yoksa TÜFE (ön kayıt)."""
    for s in (nakit, enf):
        if s is None or not len(s):
            continue
        ss = s.dropna()
        if ss.index[0] <= t0 and ss.index[-1] >= t1:
            a, b = ss[ss.index <= t0].iloc[-1], ss[ss.index <= t1].iloc[-1]
            if a > 0:
                return float(b / a)
    return 1.0


def kalan_yeni(Kf: pd.DataFrame, secim: dict, t0: pd.Timestamp, t1: pd.Timestamp, maliyet: float = 0.006) -> float:
    """O ayın (t0'dan önceki son kesit) birleşik sinyal seçimine t0'da geç, t1'de değerle (eşit ağırlık).
    Kf: ileri doldurulmuş kapanışlar."""
    onceki = [t for t in secim if t <= t0]
    if not onceki:
        return np.nan
    kodlar = [k for k in secim[max(onceki)] if k in Kf.columns]
    if not kodlar:
        return np.nan
    a, b = Kf.loc[:t0, kodlar].iloc[-1], Kf.loc[:t1, kodlar].iloc[-1]
    r = (b / a).replace([np.inf, -np.inf], np.nan).dropna()
    return float(r.mean() * (1 - maliyet)) if len(r) else np.nan


def cikis_testi(M: dict, E: pd.Series, enf: pd.Series | None, nakit: pd.Series | None, sinyal: dict,
                girisler: dict[pd.Timestamp, list[str]], yeni_secim: dict, bilanco: Bilanco | None = None,
                cikislar: dict | None = None, adet: int = RASTGELE_ADET, tohum: int = TOHUM,
                komisyon: float = 0.0) -> dict:
    """Her giriş için her kuralın çıkış haftası ve 12 aylık sonucu (fon / yeni hisse). Rastgele zamanlama kıyası:
    kuralın çıkış haftaları pozisyonlar arasında karıştırılır."""
    idx = M["K"].index
    Kf = M["K"].ffill(limit=8)
    enf_w = enf.reindex(idx).ffill().bfill() if enf is not None else None
    pozlar = []
    for t, kodlar in girisler.items():
        i = idx.get_loc(t)
        if i + H12 >= len(idx):
            continue
        haftalar = idx[i: i + H12 + 1]
        end_yol = np.concatenate([[1.0], (E.iloc[i + 1: i + H12 + 1] / E.iloc[i]).to_numpy()])
        enf_yol = (np.concatenate([[1.0], (enf_w.iloc[i + 1: i + H12 + 1] / enf_w.iloc[i]).to_numpy()])
                   if enf_w is not None else np.ones(H12 + 1))
        t1 = haftalar[H12]
        fon_c = np.array([kalan_fon(nakit, enf, haftalar[w], t1) for w in range(H12 + 1)])
        yeni_c = np.array([kalan_yeni(Kf, yeni_secim, haftalar[w], t1) for w in range(H12 + 1)])
        yeni_c = np.where(np.isnan(yeni_c), fon_c, yeni_c)
        fon_c[H12] = yeni_c[H12] = 1.0
        e12 = enf_yol[H12] - 1
        b12 = end_yol[H12] - 1
        for kod in kodlar:
            yol = pozisyon_yolu(M, kod, i, cikislar, komisyon=komisyon)
            if yol is None:
                continue
            ort = sinyal["ort10"][kod].iloc[i: i + H12 + 1].to_numpy()
            kap = Kf[kod].iloc[i: i + H12 + 1].to_numpy()
            ort_alti = np.nan_to_num(kap < ort, nan=0).astype(bool)
            hd = sinyal["hacim_dusuk"][kod].iloc[i: i + H12 + 1].fillna(False).to_numpy(dtype=bool)
            guclu = None
            if bilanco is not None and t >= BILANCO_BAS and kod in bilanco.mali:
                guclu = [bilanco.sinyaller(kod, h).get("guclu") for h in haftalar]
            y = (M["Y"][kod].iloc[i: i + H12 + 1].fillna(0).to_numpy() / 2) if kod in M["Y"] else np.zeros(H12 + 1)
            mal = y + komisyon
            # Zamanlama ölçüsü (seviyeden bağımsız): çıkınca alınan getiri − elde tutulsaydı kalan getiri (log).
            kalan = np.log(yol[H12] / yol)
            p = {"tarih": t, "kod": kod, "e12": e12, "b12": b12,
                 "fon": yol * (1 - mal) * fon_c - 1, "yeni": yol * (1 - mal) * yeni_c - 1,
                 "z_fon": np.log(fon_c) - kalan, "z_yeni": np.log(yeni_c) - kalan}
            for kural in CIKISLAR_ACIKLAMA:
                if kural == "Eb" and guclu is None:
                    continue
                p[kural] = cikis_haftasi(kural, yol, enf_yol, end_yol, ort_alti, hd, guclu)
            pozlar.append(p)

    def ozet(ps, kural, nereye):
        ps = [p for p in ps if kural in p]
        if not ps:
            return None
        w = np.array([p[kural] for p in ps])
        r = np.array([p[nereye][x] for p, x in zip(ps, w)])
        e = np.array([p["e12"] for p in ps])
        b = np.array([p["b12"] for p in ps])
        return {"n": len(ps), "ort": float(np.mean(r)), "ortanca": float(np.median(r)),
                "tufe_acik": float(np.nanmean((1 + r) / (1 + e) - 1 >= 0.10)),
                "bist_yenme": float(np.mean(r > b)), "erken_cikis": float(np.mean(w < H12)),
                "ort_tutma_ay": float(np.mean(w) / 52 * 12)}

    def _yuzdelik(ps, kural, nereye, tohum_):
        w = np.array([p[kural] for p in ps])
        S = np.vstack([p["z_" + nereye] for p in ps])
        sira = np.arange(len(ps))
        gercek = float(S[sira, w].mean())
        rng = np.random.default_rng(tohum_)
        tarihler = np.array([p["tarih"] for p in ps])
        gruplar = [np.flatnonzero(tarihler == t) for t in sorted(set(tarihler))]
        ort = np.empty(adet)
        for a in range(adet):
            ww = w.copy()
            for g in gruplar:
                ww[g] = w[rng.permutation(g)]
            ort[a] = S[sira, ww].mean()
        return gercek, float(np.median(ort)), float((ort < gercek).mean())

    def rastgele_zaman(ps, kural, nereye):
        """Zamanlama becerisi: S = o haftada çıkmanın kazancı (log; çıkınca alınan − tutulsaydı kalan getiri),
        çıkış anındaki değerden bağımsız (sonuç tutarını karıştırmak kâr alma kurallarını mekanik cezalandırırdı).
        Çıkış haftaları AYNI giriş ayının pozisyonları arasında karıştırılır (piyasanın seyri sabit, hisseye özgü
        zamanlama sınanır). Örtüşen 12 aylık pozisyonlar sahte kesinlik vermesin diye 12 kayışın her biri
        (yalnız Ocak girişleri, yalnız Şubat girişleri...) ayrı sınanır; sonuç yüzdeliklerin ortancası."""
        ps = [p for p in ps if kural in p]
        if not ps:
            return None
        w = np.array([p[kural] for p in ps])
        if (w == w[0]).all():
            return None
        gercek, medyan, _ = _yuzdelik(ps, kural, nereye, tohum)
        yuzde = []
        for k in range(12):
            alt = [p for p in ps if (p["tarih"].year * 12 + p["tarih"].month) % 12 == k]
            if len({p["tarih"] for p in alt}) >= 5 and len({p[kural] for p in alt}) > 1:
                yuzde.append(_yuzdelik(alt, kural, nereye, tohum + k)[2])
        if not yuzde:
            return None
        y = float(np.median(yuzde))
        return {"gercek": gercek, "medyan": medyan, "yuzdelik": y, "gecti": bool(y >= 0.9),
                "cikilan": float((w < H12).mean())}

    out = {"pozisyon": len(pozlar), "kurallar": {}}
    for kural in CIKISLAR_ACIKLAMA:
        for nereye in ("fon", "yeni"):
            o = ozet(pozlar, kural, nereye)
            if o is None:
                continue
            yarilar = {}
            for ad, a, b in YARILAR:
                ps = [p for p in pozlar if pd.Timestamp(a) <= p["tarih"] <= pd.Timestamp(b) and kural in p]
                yo, y12 = ozet(ps, kural, nereye), ozet(ps, "E12", nereye)
                yarilar[ad] = (yo["ort"] - y12["ort"]) if yo and y12 else np.nan
            o["yarilar"] = yarilar
            if kural == "Eb":
                b12 = ozet([p for p in pozlar if "Eb" in p], "E12", nereye)
                o["e12_ayni_donem"] = b12["ort"] if b12 else np.nan
            # Aynı ay içinde karıştırma paranın nereye gittiğinden etkilenmez (aynı ayın çarpanları ortak): bir kez hesapla.
            o["rastgele"] = (None if kural == "E12" else rastgele_zaman(pozlar, kural, nereye) if nereye == "fon"
                             else out["kurallar"][(kural, "fon")]["rastgele"])
            out["kurallar"][(kural, nereye)] = o
    return out


def cikis_gecti(o: dict, e12: dict) -> bool:
    if not o or not e12 or not o.get("rastgele"):
        return False
    taban = o.get("e12_ayni_donem", e12["ort"])
    yari = [v for v in o["yarilar"].values() if v == v]   # Eb yalnız 2018+: tek yarı
    return bool(o["ort"] > taban and o["rastgele"]["gecti"] and yari and min(yari) > 0)


# ----------------------------------------------------------------- rapor
def _y(v, isaret=True) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"%{v*100:+.0f}" if isaret else f"%{v*100:.0f}"


def _k(v) -> str:
    return "–" if v is None or v != v else f"{v:.2f}x"


def profil_tablosu(profiller: dict) -> str:
    sat = ["| Sinyal | Ne zaman | Ayda sinyal | Sinyalde kaymak oranı | Taban | Kat | Kazananda görülme | "
           "Kaybedende görülme | Ayırt | Yıl tutarlılığı | 2006-15 kat | 2016-24 kat | Ortanca göreceli (sinyal / diğer) | Umut verici |",
           "|" + "---|" * 14]
    for (s, zaman), p in profiller.items():
        if not p:
            continue
        y = p["yarilar"]
        sat.append(f"| {SINYALLER[s]} | {zaman} | {p['aylik_sinyal']:.1f} | {_y(p['sinyalde_kaymak'], False)} | "
                   f"{_y(p['taban'], False)} | {_k(p['kat'])} | {_y(p['kazananda'], False)} | {_y(p['kaybedende'], False)} | "
                   f"{_k(p['ayirt'])} | {_y(p['yil_tutarlilik'], False)} ({p['yil_sayisi']} yıl) | "
                   f"{_k(y.get('2006-2015'))} | {_k(y.get('2016-2024'))} | "
                   f"{_y(p['ortanca_sinyal'])} / {_y(p['ortanca_diger'])} | {'✅' if umut_verici(p) else ''} |")
    return "\n".join(sat)


def rapor(s: dict) -> str:
    L = [f"# Kaymağı yenmeden önce yakalamak: büyük yükselişlerin öncü sinyalleri ve kâr alma zamanı ({date.today():%d.%m.%Y})",
         "", "Bilgi amaçlıdır, yatırım tavsiyesi değildir. Kurallar sonuçlara bakılmadan önce yazıldı "
         "(config/on_kayit.yaml, kaymak_testi, 10.12.2026). Canlı kurallar değişmedi.", "",
         "## Nasıl ölçüldü", "",
         f"- **Dönem:** {s['bas']:%m.%Y} - {s['bit']:%m.%Y} arası her ay sonu ({s['kesit']} kesit). Her kesitte o günün en likit "
         f"{N_EVREN} hissesi (ortalama {s['evren_ort']:.0f}); borsadan sonradan çıkan {s['cikan']} pay dahil (ayrılışta -%30).",
         f"- **Kaymak:** sonraki 12 ayda BIST 100'ün en az **2 katı** getiri (endeks %30 yaptıysa hisse en az %160). "
         f"**Kaybeden:** endeksin %30+ gerisinde. Gözlemlerin %{s['taban']*100:.1f}'i kaymak, %{s['kaybeden_oran']*100:.0f}'i kaybeden.",
         "- **Sinyaller yalnızca o gün bilinenle:** fiyat ve hacim o haftaya kadar; bilanço o gün açıklanmış son çeyrek "
         "(yalnız 2018+). 'Son 6 ayda' satırı: sinyal yükselişin başlangıcından 1-6 ay önce görülmüş mü.",
         "- **İşe yarar mı ölçüsü:** 'Kat' = sinyal verenlerde kaymak oranı / taban oran. 'Ayırt' = sinyal kazananlarda "
         "kaybedenlere göre kaç kat sık. Kazananların çoğunda görünen ama kaybedenlerde de aynı sıklıkta görünen "
         "sinyalin ayırt değeri 1 civarıdır: işe yaramaz.",
         f"- **Umut verici ölçütü (hepsi):** kat ≥ {KAT_ESIK}, ayırt ≥ {AYIRT_ESIK}, yılların ≥ %{YIL_ESIK*100:.0f}'inde "
         f"sinyalliler daha çok kaymak çıkarmış, iki yarıda da kat ≥ {YARI_ESIK}, ayda en az {MIN_AYLIK} sinyal.", ""]
    L += ["## 1. Kaymağı yenenler önceden ayırt edilebiliyor muydu?", "", profil_tablosu(s["profiller"]), ""]
    gecen = [k for k, p in s["profiller"].items() if umut_verici(p)]
    L.append("- Ölçütlerin hepsini geçen sinyal: " + (", ".join(f"{SINYALLER[a]} ({z})" for a, z in gecen) if gecen else "**yok**") + ".")
    L.append(f"- Bu tabloda {len(s['profiller'])} karşılaştırma var; birkaçının şans eseri iyi görünmesi beklenir. "
             "Bu yüzden bir sinyal ayrıca ticaret testini ve Deflated Sharpe'ı geçmeli.")
    L += ["", "### Makro tetikleyiciler (açıklayıcı)", "",
          s["makro"].to_markdown(index=False, floatfmt=".2f") if len(s["makro"]) else "Veri yok.", ""]
    L += ["## 2. Sinyalle alınsaydı: aynı ay aynı evrenden rastgele seçime göre", "",
          "Her ay sinyal verenlerden en çok 10 hisse (eşit ağırlık); rastgele portföy aynı ay aynı sayıda hisse. Ölçüt %90.", "",
          "| Sinyal | Ayda seçilen | 6 ay ort. | 6 ay rastgele ortanca | 6 ay yüzdelik | 12 ay ort. | 12 ay rastgele ortanca | 12 ay yüzdelik | DSR (6 ay, TÜFE üstü) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for sname, t in s["ticaret"].items():
        a, b, d = t.get("6 ay"), t.get("12 ay"), s["dsr"].get(sname)
        h = lambda r, k: "–" if not r else (_y(r[k]) if k != "yuzdelik" else f"%{r[k]*100:.0f}{' ✅' if r['gecti'] else ''}")
        dsr = "–" if not d or d.get("dsr") is None else f"%{d['dsr']*100:.0f}{' ✅' if d['dsr'] >= 0.95 else ''}"
        L.append(f"| {SINYALLER[sname]} | {t['aylik_secim']:.1f} | {h(a,'strateji')} | {h(a,'rastgele_medyan')} | {h(a,'yuzdelik')} | "
                 f"{h(b,'strateji')} | {h(b,'rastgele_medyan')} | {h(b,'yuzdelik')} | {dsr} |")
    L += ["", f"Deflated Sharpe {s['deneme']} deneme hesaba katılarak (proje geneli + bu testteki varyantlar).", ""]
    L += ["## 3. Ne zaman çıkmalı? Sabit 12 ay mı, kâr alma kuralı mı", "",
          "Stop yok; yalnız kâr alma. Her kural 4 haftada bir kontrol edilir. Sonuç her pozisyon için girişten 12 ay "
          "sonraki toplam getiridir: kural erken çıkardıysa para kalan süre katılım fonunda (fon geçmişi yoksa TÜFE) "
          "ya da o ayın birleşik sinyal seçiminde değerlenir. 'Rastgele zamanlama': aynı çıkış süreleri pozisyonlar arasında "
          "karıştırılır; kural %90'ından iyi değilse zamanlama becerisi yok demektir.", ""]
    for baslik, c in (("Birleşik sinyal girişleri", s["cikis"]), ("Rastgele girişler (çıkış kuralı tek başına)", s["cikis_rastgele"])):
        L += [f"### {baslik} ({c['pozisyon']} pozisyon)", "",
              "| Kural | Para nereye | Ort. 12 ay | Ortanca | TÜFE'yi 10+ puan yenen | BIST 100'ü yenen | Erken çıkış | Ort. tutma (ay) | "
              "Fark: 2006-15 / 2016-24 (kural − 12 ay tut) | Rastgele zamanlamaya göre | Geçti |",
              "|" + "---|" * 11]
        e12 = c["kurallar"].get(("E12", "fon"))
        for (kural, nereye), o in c["kurallar"].items():
            if kural == "E12" and nereye == "yeni":
                continue
            r = o.get("rastgele")
            rz = "–" if not r else f"%{r['yuzdelik']*100:.0f}"
            y = o["yarilar"]
            ek = f" (aynı dönemde 12 ay tut: {_y(o['e12_ayni_donem'])})" if kural == "Eb" else ""
            L.append(f"| {CIKISLAR_ACIKLAMA[kural]}{ek} | {'katılım fonu' if nereye == 'fon' else 'yeni sinyal hissesi'} | "
                     f"{_y(o['ort'])} | {_y(o['ortanca'])} | {_y(o['tufe_acik'], False)} | {_y(o['bist_yenme'], False)} | "
                     f"{_y(o['erken_cikis'], False)} | {o['ort_tutma_ay']:.1f} | {_y(y.get('2006-2015'))} / {_y(y.get('2016-2024'))} | "
                     f"{rz} | {'✅' if kural not in ('E12',) and cikis_gecti(o, e12) else ''} |")
        L.append("")
    L += ["## Bundan sonrası", "", s["kilit"], "",
          "- Kurum hedef fiyatı revizyonlarının geçmiş arşivi yok: bu sinyal geçmişte sınanamadı; "
          "data/beklentiler kaydı biriktikçe ileri izlenebilir.",
          f"- İleri izleme: bugünkü birleşik sinyal listesi data/kaymak_izleme.csv'ye tarihli yazıldı ({s['izleme']} hisse). "
          "Bu liste öneri değildir; sinyalin ileride kaymak çıkarıp çıkarmadığını dürüstçe ölçmek için tutulur.", ""]
    if s.get("bugun") is not None and len(s["bugun"]):
        L += ["### Bugün sinyal verenler (yalnız bilgi; ölçütü geçmeyen sinyal kural sayılmaz)", "",
              s["bugun"].to_markdown(index=False), ""]
    return "\n".join(L)


# ----------------------------------------------------------------- çalıştırma
def calistir(fiyatlar: dict, endeks: pd.Series, enflasyon: pd.Series | None, nakit: pd.Series | None,
             sektor: dict, mali: dict, cikislar: dict, bitis: pd.Timestamp, komisyon: float = 0.002,
             adet: int = RASTGELE_ADET, kaydet: bool = True) -> dict:
    from src import dogruluk as dg

    tarihler = endeks.index
    M = matrisler(fiyatlar, tarihler)
    sinyal = fiyat_sinyalleri(M, endeks, sektor)
    ileri6 = ileri_getiriler(M, H6, cikislar, komisyon)
    ileri12 = ileri_getiriler(M, H12, cikislar, komisyon)
    son_kesit = min(bitis - pd.Timedelta(weeks=H12), tarihler[-1])
    kt = ay_sonlari(tarihler, max(ILK_KESIT, tarihler[0] + pd.Timedelta(weeks=MIN_HAFTA)), son_kesit)
    enf = enflasyon.reindex(tarihler).ffill() if enflasyon is not None else None
    tufe_y = (enf / enf.shift(52) - 1) if enf is not None else None
    bil = Bilanco(mali, tufe_y)
    d = kesitler(M, endeks, sinyal, kt, ileri6, ileri12, bil, cikislar)
    d = son6_ekle(d)
    profiller = {}
    for s_ in SINYALLER:
        profiller[(s_, "şimdi")] = profil_satiri(d, s_)
        profiller[(s_, "son 6 ayda")] = profil_satiri(d, f"{s_}_6a")
    ticaret, dsr = {}, {}
    n_deneme = dg.deneme_sayisi() + len(SINYALLER) + len(CIKISLAR_ACIKLAMA)
    sr_var = dg.sharpe_varyansi("6 ay")
    for s_ in SINYALLER:
        ticaret[s_] = ticaret_testi(d, s_, adet)
        x = dsr_6ay(d, s_, enf)
        if kaydet and len(x):
            dg.deneme_kaydet(TEST_ADI, s_, "6 ay", x)
        dsr[s_] = dg.deflated_sharpe(x, n_deneme, sr_var) if len(x) >= 5 else None
    yeni = secimler(d, BIRLESIK)
    cikis = cikis_testi(M, endeks, enf, nakit, sinyal, yeni, yeni, bil, cikislar, adet=adet, komisyon=komisyon)
    rng = np.random.default_rng(TOHUM)
    rast_giris = {t: list(rng.choice(g["kod"].to_numpy(), size=min(N_SECIM, len(g)), replace=False))
                  for t, g in d.groupby("tarih")}
    cikis_r = cikis_testi(M, endeks, enf, nakit, sinyal, rast_giris, yeni, bil, cikislar, adet=adet, komisyon=komisyon)
    x = d[d["kaymak"].notna()]
    return {"d": d, "M": M, "sinyal": sinyal, "bas": kt[0] if kt else ILK_KESIT, "bit": kt[-1] if kt else bitis,
            "kesit": len(kt), "evren_ort": float(d.groupby("tarih").size().mean()) if len(d) else 0.0,
            "taban": float(x["kaymak"].astype(bool).mean()) if len(x) else np.nan,
            "kaybeden_oran": float(x["kaybeden"].astype(bool).mean()) if len(x) else np.nan,
            "profiller": profiller, "makro": makro_tablosu(d, endeks, enf), "ticaret": ticaret, "dsr": dsr,
            "deneme": n_deneme, "cikis": cikis, "cikis_rastgele": cikis_r, "cikan": len(cikislar or {})}


def bugunku_liste(fiyatlar: dict, endeks: pd.Series, sektor: dict, cikislar: dict) -> pd.DataFrame:
    """Son haftanın birleşik sinyal listesi (bilgi + ileri izleme). Gelecek getirisi kullanılmaz."""
    M = matrisler(fiyatlar, endeks.index)
    sinyal = fiyat_sinyalleri(M, endeks, sektor)
    t = endeks.index[-1]
    bos = pd.DataFrame(np.nan, index=M["K"].index, columns=M["K"].columns)
    d = kesitler(M, endeks, sinyal, [t], bos, bos, None, cikislar)
    if not len(d):
        return pd.DataFrame()
    g = d[d[BIRLESIK]].sort_values(["fiyat_sayisi", "likit_sira"], ascending=[False, True]).head(15)
    return pd.DataFrame({"Tarih": t.date(), "Hisse": g["kod"], "Sektör": [sektor.get(k, "–") for k in g["kod"]],
                         "Sinyal sayısı": g["fiyat_sayisi"],
                         "Sinyaller": [", ".join(s for s in FIYAT_SINYALLERI if r[s]) for _, r in g.iterrows()]})


def main() -> int:
    import borsapy as bp

    from src import dogruluk as dg
    from src import evren, tms29
    from src import sinyal_testi as st
    from src import katilim_fonu as kf
    from src import temel_test as tt
    from src.temel_skor import kurallari_oku

    kural = kurallari_oku()["geri_test"]
    acik = dg.kilit_acik_mi(TEST_ADI)
    if acik:
        dg.kilit_acilisi_kaydet(TEST_ADI)
    bugun = pd.Timestamp(date.today())
    bitis = bugun if acik else min(GELISTIRME_BITIS, dg.kilit_tarihi() - pd.Timedelta(days=1))
    try:
        tms29.yukle()
    except Exception as e:
        print(f"[uyari] TMS 29: {type(e).__name__}", file=sys.stderr)

    kodlar = [c["symbol"] for c in bp.Index("XUTUM").components]
    fiyatlar, endeks, enflasyon = st.uzun_veri(kodlar, "2004-01-01")
    cikislar = dict(st.CIKISLAR)
    print(f"[bilgi] {len(fiyatlar)} hisse, borsadan çıkan {len(cikislar)}, endeks {endeks.index[0].date()}+", file=sys.stderr)
    if enflasyon is not None:
        endeks = endeks[endeks.index >= enflasyon.index[0]]
    try:
        sektor = evren.sektor_haritasi()
    except Exception as e:
        print(f"[uyari] sektör: {type(e).__name__}", file=sys.stderr)
        sektor = {}
    nakit = None
    try:
        kod, s = kf.seri(kurallari_oku().get("getiri_varsayimlari", {}).get("katilim_fon_kodu"), "2005-01-01")
        if s is not None:
            nakit = s.resample("W-FRI").last().ffill()
            print(f"[bilgi] katılım fonu {kod} {s.index[0].date()}+", file=sys.stderr)
    except Exception as e:
        print(f"[uyari] katılım fonu: {type(e).__name__}", file=sys.stderr)

    tam = (dict(fiyatlar), endeks.copy())
    # Kilitli dönem hiç kullanılmasın
    endeks_k = endeks[endeks.index <= bitis]
    fiyatlar_k = {k: v[v.index <= bitis] for k, v in fiyatlar.items()}
    fiyatlar_k = {k: v for k, v in fiyatlar_k.items() if len(v)}

    # Bilanço: 2018+'da en az bir ay en likit 250'ye girmiş hisseler
    M0 = matrisler(fiyatlar_k, endeks_k.index)
    adaylar = set()
    for t in ay_sonlari(endeks_k.index, BILANCO_BAS, bitis):
        adaylar |= set(evren_sec(M0["K"], M0["T"], t, cikislar=cikislar))
    son = tt.aciklanmis_son_ceyrek(bugun.date())
    ceyrekler, (y, c) = [], (2016, 1)
    while (y, c) <= son:
        ceyrekler.append((y, c))
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    mali = {}
    from concurrent.futures import ThreadPoolExecutor

    def al(k):
        try:
            return k, tt.mali_veri(k, ceyrekler)
        except Exception as e:
            print(f"[uyari] {k} bilanço: {type(e).__name__}", file=sys.stderr)
            return k, None
    with ThreadPoolExecutor(max_workers=6) as h:
        mali = {k: v for k, v in h.map(al, sorted(adaylar)) if v}
    print(f"[bilgi] bilanço {len(mali)}/{len(adaylar)} hisse", file=sys.stderr)

    s = calistir(fiyatlar_k, endeks_k, enflasyon[enflasyon.index <= bitis] if enflasyon is not None else None,
                 nakit[nakit.index <= bitis] if nakit is not None else None, sektor, mali, cikislar, bitis,
                 komisyon=kural.get("komisyon", 0.002) or 0.0)
    s["kilit"] = dg.kilit_md(TEST_ADI, acik)
    bugun_df = bugunku_liste(*tam, sektor, cikislar)
    s["bugun"] = bugun_df
    s["izleme"] = len(bugun_df)
    izleme = KOK / "data" / "kaymak_izleme.csv"
    izleme.parent.mkdir(exist_ok=True)
    if len(bugun_df):
        eski = pd.read_csv(izleme) if izleme.exists() else pd.DataFrame()
        yeni = pd.concat([eski, bugun_df.assign(Tarih=bugun_df["Tarih"].astype(str))], ignore_index=True)
        yeni.drop_duplicates(subset=["Tarih", "Hisse"], keep="last").to_csv(izleme, index=False)
    s["d"].drop(columns=[c for c in s["d"].columns if c.endswith("_6a")]).to_csv(
        KOK / "raporlar" / f"kaymak_kesitler_{date.today().isoformat()}.csv", index=False)
    metin = rapor(s)
    yol = KOK / "raporlar" / f"kaymak_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
