"""Kâr alma çıkışı: zirvede mi, yoksa fiyat adil değerden çok uzaklaşınca mı? (10 Ara 2026, kullanıcı sorusu)

Soru: "Zirveyi geçtiğinde mi çıksak, yoksa değerleme yapıyoruz, fiyat adil değerden çok uzaklaşınca mı?"
Hisseyi ufuk sonuna (6 / 12 ay) kadar tutmaya (T) karşı beş kâr alma kuralı sınanır. Stop yok: her kural yalnızca
pozisyon KÂRDAYKEN çıkar (getiri, aynı dönemdeki TÜFE artışını en az 10 puan geçmiş).

    Z1  Zirve kırılımı: önceki kontrol gününden bu yana bir kapanış, kendinden önceki 52 haftanın zirvesini aştı
    Z2  Zirveden geri çekilme: kapanış, alımdan sonraki en yüksek kapanışın %15+ altında
    D1  Fiyat adil değerin en az 1,5 katı
    D2  Fiyat adil değerin en az 2 katı
    DZ  D1 ve Z2 birlikte (pahalı ve dönmüş)

Adil değer: src/adil_deger.py modelleri, kuzey_testi.pahalilik (model potansiyellerinin medyanı, en az 2 model),
her kontrol gününde o gün açıklanmış bilanço ve TMS 29 kayıt birimi düzeltmesiyle (geleceğe bakmadan).

Girişler: G1 her ay değerlenebilen en likit 100 hisse (kuralın genel davranışı); G2 her ay kuzey_testi alım
kuralını geçen en yüksek potansiyelli 10 hisse (ucuzken alınanlar). Çıkıştan sonra para ufuk sonuna kadar
katılım fonunda (fon) ya da o ayın G2 listesinde (yeni).

Ölçüt (config/on_kayit.yaml, cikis_testi, 10.12.2026): 6 ve 12 ayın ikisinde de ortalama T'den iyi, TÜFE'yi açık
farkla yenme oranı T'ninkinden düşük değil, iki alt dönemde de T'den iyi, rastgele zamanlamanın %90'ından iyi.
Sabitler sonuçlara bakılmadan yazıldı; sonuçtan sonra değiştirilmez.

    python -m src.cikis_testi   -> raporlar/cikis_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

KOK = Path(__file__).resolve().parent.parent
TEST_ADI = "cikis_testi"

# ----------------------------------------------------------------- sabitler (ön kayıt)
BASLANGIC = pd.Timestamp("2019-04-15")
GELISTIRME_BITIS = pd.Timestamp("2025-12-31")
UFUKLAR = (6, 12)
KARDA_FARK = 0.10          # kârda: getiri >= TÜFE artışı + 10 puan
ZIRVE_GUN = 252            # 52 hafta
GERI_CEKILME = 0.15        # alımdan sonraki zirveden %15
D1_KAT, D2_KAT = 1.5, 2.0  # fiyat / adil değer
G2_ADET = 10
GECIS_MALIYETI = 0.006     # yeni hisseye geçişte alış-satış maliyeti
ACIK_FARK = 0.10           # yıllık; 6 ayda 5 puan
RASTGELE_ADET = 500
TOHUM = 17
SON_VERI_GUN = 10          # kesitte hisse sayılmak için son işlemi en fazla bu kadar gün önce
YARILAR = (("2019-04 - 2021-12", "2019-01-01", "2021-12-31"), ("2022-01 - 2024-12", "2022-01-01", "2024-12-31"))

KURALLAR = {
    "T": "Ufuk sonuna kadar tut (taban)",
    "Z1": "Zirve kırılımında sat (52 haftalık zirve aşıldı)",
    "Z2": "Zirveden %15 geri çekilince sat",
    "D1": "Fiyat adil değerin 1,5 katına çıkınca sat",
    "D2": "Fiyat adil değerin 2 katına çıkınca sat",
    "DZ": "Adil değerin 1,5 katı VE zirveden %15 geri çekilme",
}
GIRISLER = {
    "G1": "Değerlenebilen en likit 100 hissenin hepsi (her ay)",
    "G2": "Değer alımı: kuzey alım kuralını geçen en yüksek potansiyelli 10 hisse (her ay)",
}
YERLER = {"fon": "katılım fonu", "yeni": "o ayın değer alım listesi"}


# ----------------------------------------------------------------- fiyat yardımcıları (saf)
class Fiyatlar:
    """Günlük fiyat sorguları (önbellekli). gunluk: kod -> DataFrame(Open, Close[, Volume]); attrs borsadan_cikti."""

    def __init__(self, gunluk: dict):
        self.g = gunluk
        self._zirve: dict = {}
        self._on: dict = {}

    def _bellek(self, anahtar, f):
        if anahtar not in self._on:
            self._on[anahtar] = f()
        return self._on[anahtar]

    def acilis(self, kod, t) -> float | None:
        """t'den sonraki ilk işlem gününün açılışı (yoksa kapanış)."""
        def f():
            g = self.g.get(kod)
            if g is None:
                return None
            s = g[g.index > t]
            if s.empty:
                return None
            o = s["Open"].iloc[0] if "Open" in s else np.nan
            return float(o) if pd.notna(o) and o > 0 else float(s["Close"].iloc[0])
        return self._bellek(("a", kod, t), f)

    def kapanis(self, kod, t) -> float | None:
        def f():
            g = self.g.get(kod)
            if g is None:
                return None
            k = g["Close"][g.index <= t]
            return float(k.iloc[-1]) if len(k) else None
        return self._bellek(("k", kod, t), f)

    def cikti(self, kod, t) -> bool:
        """t'ye kadar borsadan çıktı mı (ayrılış işaretli ve son işlem t'den 30 günden eski)?"""
        g = self.g.get(kod)
        return bool(g is not None and g.attrs.get("borsadan_cikti") and g.index[-1] < t - pd.Timedelta(days=30))

    def degeri(self, kod, giris_t, t) -> float | None:
        """giris_t ertesi açılışta alınan hissenin t ertesi açılışta satılınca çarpanı. Borsadan çıktıysa son kapanış
        × (1 + ayrılış getirisi); veri yoksa None."""
        from src import evren_gecmisi as eg

        a = self.acilis(kod, giris_t)
        if not a:
            return None
        if self.cikti(kod, t):
            return float(self.g[kod]["Close"].iloc[-1]) / a * (1 + eg.AYRILIS_GETIRISI)
        b = self.acilis(kod, t)
        if b is None:
            b = self.kapanis(kod, t)
        return b / a if b else None

    def zirve_gunleri(self, kod) -> pd.Series:
        """Gün gün: kapanış kendinden önceki ZIRVE_GUN işlem gününün en yüksek kapanışını aştı mı."""
        if kod not in self._zirve:
            k = self.g[kod]["Close"]
            onceki = k.shift(1).rolling(ZIRVE_GUN, min_periods=int(ZIRVE_GUN * 0.8)).max()
            self._zirve[kod] = (k > onceki).fillna(False)
        return self._zirve[kod]

    def zirve_kirildi(self, kod, t0, t1) -> bool:
        """(t0, t1] aralığında en az bir gün 52 haftalık zirve aşıldı mı?"""
        z = self.zirve_gunleri(kod)
        return bool(z[(z.index > t0) & (z.index <= t1)].any())

    def alimdan_beri_zirve(self, kod, giris_t, t) -> float | None:
        g = self.g.get(kod)
        if g is None:
            return None
        k = g["Close"][(g.index > giris_t) & (g.index <= t)]
        return float(k.max()) if len(k) else None


def seri_deger(s: pd.Series | None, t: pd.Timestamp) -> float | None:
    if s is None or not len(s):
        return None
    x = s.dropna()
    x = x[x.index <= t]
    return float(x.iloc[-1]) if len(x) else None


def seri_carpan(s: pd.Series | None, a: pd.Timestamp, b: pd.Timestamp) -> float | None:
    """s(b) / s(a); s a'yı kapsamıyorsa None."""
    if s is None or not len(s):
        return None
    x = s.dropna()
    if x.index[0] > a + pd.Timedelta(days=31) or x.index[-1] < b - pd.Timedelta(days=31):
        return None
    va, vb = seri_deger(x, a), seri_deger(x, b)
    return vb / va if va and vb else None


# ----------------------------------------------------------------- kurallar (saf)
def karda_mi(getiri: float, tufe_artis: float | None) -> bool:
    return tufe_artis is not None and getiri >= tufe_artis + KARDA_FARK


def kural_tetik(kural: str, karda: bool, zirve_kirildi: bool, geri_cekildi: bool, pahalilik: float | None) -> bool:
    """pahalilik: modellerin potansiyel medyanı (−0.5 = fiyat adil değerin 2 katı); None = hesaplanamadı."""
    if kural == "T" or not karda:
        return False
    p1 = pahalilik is not None and pahalilik <= 1 / D1_KAT - 1
    p2 = pahalilik is not None and pahalilik <= 1 / D2_KAT - 1
    return {"Z1": zirve_kirildi, "Z2": geri_cekildi, "D1": p1, "D2": p2, "DZ": p1 and geri_cekildi}[kural]


@dataclass
class Pozisyon:
    kod: str
    giris: pd.Timestamp
    grup: str
    ufuk: int
    v: np.ndarray                    # k=0..H: k. kontrol günü ertesi açılışta satılsaydı çarpan (v[0]=1)
    cikis: dict = field(default_factory=dict)   # kural -> çıkış k (1..H; H = ufuk sonu)
    fon: np.ndarray | None = None    # k -> paranın k'dan ufuk sonuna fondaki çarpanı
    yeni: np.ndarray | None = None   # k -> yeni hisselerdeki çarpanı (maliyet düşülmüş)
    tufe: float = np.nan             # giriş -> ufuk sonu TÜFE artışı (değerlendirme)
    bist: float = np.nan             # giriş -> ufuk sonu BIST 100
    degerleme_yok: float = 0.0       # kontrol günlerinin kaçında adil değer hesaplanamadı (oran)

    def sonuc(self, kural: str, yer: str) -> float:
        k, H = self.cikis[kural], self.ufuk
        if k >= H:
            return float(self.v[H] - 1)
        c = (self.fon if yer == "fon" else self.yeni)[k]
        return float(self.v[k] * c - 1)

    def zamanlama(self, k: int, yer: str) -> float:
        """Seviyeden bağımsız çıkış kazancı (log): çıkınca alınan − tutulsaydı kalan."""
        H = self.ufuk
        if k >= H:
            return 0.0
        c = (self.fon if yer == "fon" else self.yeni)[k]
        return float(np.log(c) - np.log(self.v[H] / self.v[k]))


def pozisyon_kur(kod: str, i0: int, H: int, grup: str, tarihler: list, f: Fiyatlar, pahalilik: dict,
                 tufe: pd.Series | None, endeks: pd.Series | None, nakit: pd.Series | None,
                 yeni_liste: dict) -> Pozisyon | None:
    """tarihler[i0] karar günü; kontrol günleri tarihler[i0+1..i0+H]. pahalilik: t -> Series(kod -> değer).
    yeni_liste: t -> o ayın G2 kodları."""
    if i0 + H >= len(tarihler):
        return None
    t0 = tarihler[i0]
    giris = f.acilis(kod, t0)
    if not giris:
        return None
    gun = tarihler[i0: i0 + H + 1]
    v = np.ones(H + 1)
    for k in range(1, H + 1):
        x = f.degeri(kod, t0, gun[k])
        v[k] = x if x is not None else v[k - 1]
    # paranın gideceği yerler
    tH = gun[H]
    fon = np.ones(H + 1)
    yeni = np.ones(H + 1)
    for k in range(1, H):
        c = seri_carpan(nakit, gun[k], tH) or seri_carpan(tufe, gun[k], tH) or 1.0
        fon[k] = c
        kodlar = [x for x in yeni_liste.get(gun[k], []) if x != kod]
        r = [f.degeri(x, gun[k], tH) for x in kodlar]
        r = [x for x in r if x is not None and np.isfinite(x)]
        yeni[k] = float(np.mean(r)) * (1 - GECIS_MALIYETI) if r else c
    p = Pozisyon(kod, t0, grup, H, v, fon=fon, yeni=yeni)
    p.tufe = (seri_carpan(tufe, t0, tH) or np.nan) - 1
    p.bist = (seri_carpan(endeks, t0, tH) or np.nan) - 1
    # kuralların çıkış ayı (k = 1..H-1 kontrol; tetiklenmezse H)
    for kural in KURALLAR:
        p.cikis[kural] = H
    bos = 0
    for k in range(1, H):
        t, onceki = gun[k], gun[k - 1]
        if f.cikti(kod, t):
            break                                     # borsadan çıktı: satılamaz, değer sabit
        kap = f.kapanis(kod, t)
        if not kap:
            continue
        getiri = kap / giris - 1
        ta = seri_carpan(tufe, t0 - pd.DateOffset(months=1), t - pd.DateOffset(months=1))  # o gün bilinen TÜFE
        karda = karda_mi(getiri, None if ta is None else ta - 1)
        zk = f.zirve_kirildi(kod, onceki, t)
        tepe = f.alimdan_beri_zirve(kod, t0, t)
        geri = bool(tepe and kap <= tepe * (1 - GERI_CEKILME))
        ps = pahalilik.get(t)
        pv = ps.get(kod) if ps is not None else None
        pv = None if pv is None or pd.isna(pv) else float(pv)
        if pv is None:
            bos += 1
        for kural in KURALLAR:
            if p.cikis[kural] == H and kural_tetik(kural, karda, zk, geri, pv):
                p.cikis[kural] = k
    p.degerleme_yok = bos / max(H - 1, 1)
    return p


# ----------------------------------------------------------------- özet ve rastgele zamanlama (saf)
def ozet(ps: list[Pozisyon], kural: str, yer: str) -> dict | None:
    if not ps:
        return None
    H = ps[0].ufuk
    r = np.array([p.sonuc(kural, yer) for p in ps])
    e = np.array([p.tufe for p in ps])
    b = np.array([p.bist for p in ps])
    k = np.array([p.cikis[kural] for p in ps])
    reel = (1 + r) / (1 + e) - 1
    ok = np.isfinite(reel)
    erken = k < H
    kacan = [p.v[H] / p.v[p.cikis[kural]] - 1 for p in ps if p.cikis[kural] < H]
    return {"n": len(ps), "ort": float(np.mean(r)), "ortanca": float(np.median(r)),
            "tufe_acik": float(np.mean(reel[ok] >= ACIK_FARK * H / 12)) if ok.any() else np.nan,
            "bist_yenme": float(np.mean(r[np.isfinite(b)] > b[np.isfinite(b)])) if np.isfinite(b).any() else np.nan,
            "erken_cikis": float(erken.mean()), "ort_tutma": float(k.mean()),
            "kacan_ort": float(np.mean(kacan)) if kacan else np.nan,
            "kacan_ortanca": float(np.median(kacan)) if kacan else np.nan}


def _yuzdelik(ps: list[Pozisyon], kural: str, yer: str, adet: int, tohum: int) -> float:
    w = np.array([p.cikis[kural] for p in ps])
    S = np.array([[p.zamanlama(k, yer) for k in range(p.ufuk + 1)] for p in ps])
    sira = np.arange(len(ps))
    gercek = float(S[sira, w].mean())
    tarih = np.array([p.giris for p in ps])
    gruplar = [np.flatnonzero(tarih == t) for t in sorted(set(tarih))]
    rng = np.random.default_rng(tohum)
    ort = np.empty(adet)
    for a in range(adet):
        ww = w.copy()
        for g in gruplar:
            ww[g] = w[rng.permutation(g)]
        ort[a] = S[sira, ww].mean()
    return float((ort < gercek).mean())


def rastgele_zaman(ps: list[Pozisyon], kural: str, yer: str, adet: int = RASTGELE_ADET,
                   tohum: int = TOHUM) -> dict | None:
    """Çıkış ayları AYNI giriş ayının pozisyonları arasında karıştırılır (piyasanın seyri sabit, hisseye özgü
    zamanlama sınanır). Ardışık ayların pozisyonları örtüştüğü için ufuk kadar kayış (yalnız Ocak, Temmuz...
    girişleri; 12 ayda 12, 6 ayda 6 kayış) ayrı sınanır; sonuç yüzdeliklerin ortancası."""
    if not ps:
        return None
    H = ps[0].ufuk
    w = np.array([p.cikis[kural] for p in ps])
    if (w == w[0]).all():
        return None
    yuzde = []
    for kay in range(H):
        alt = [p for p in ps if (p.giris.year * 12 + p.giris.month) % H == kay]
        if len({p.giris for p in alt}) >= 5 and len({p.cikis[kural] for p in alt}) > 1:
            yuzde.append(_yuzdelik(alt, kural, yer, adet, tohum + kay))
    if not yuzde:
        return None
    y = float(np.median(yuzde))
    return {"yuzdelik": y, "gecti": bool(y >= 0.90), "kayis": len(yuzde)}


def degerlendir(ps: list[Pozisyon], kural: str, yer: str, adet: int = RASTGELE_ADET) -> dict | None:
    """Tek ufuk için kural - T kıyası ve ölçütün dört koşulu."""
    o, t = ozet(ps, kural, yer), ozet(ps, "T", yer)
    if not o or not t:
        return None
    yarilar = {}
    for ad_, a, b in YARILAR:
        alt = [p for p in ps if pd.Timestamp(a) <= p.giris <= pd.Timestamp(b)]
        oa, ta = ozet(alt, kural, yer), ozet(alt, "T", yer)
        yarilar[ad_] = (oa["ort"] - ta["ort"]) if oa and ta else np.nan
    rz = rastgele_zaman(ps, kural, yer, adet)
    kosul = {
        "ortalama": o["ort"] > t["ort"],
        "tufe": bool(o["tufe_acik"] >= t["tufe_acik"]) if np.isfinite(o["tufe_acik"]) else False,
        "yarilar": bool(all(np.isfinite(v) and v > 0 for v in yarilar.values())),
        "rastgele": bool(rz and rz["gecti"]),
    }
    return {"ozet": o, "taban": t, "yarilar": yarilar, "rastgele": rz, "kosul": kosul, "gecti": all(kosul.values())}


# ----------------------------------------------------------------- akış (veri yüklendikten sonra)
def kesitleri_hazirla(tarihler, gunluk, endeks, pay, mali, sektor) -> dict:
    """Kontrol günü -> kuzey_testi.kesit_isaretli çıktısı (adil değer, pahalılık, alım işareti). Kesite yalnızca o gün
    hâlâ işlem gören hisseler girer (borsadan çıkmış payın eski fiyatı emsal medyanını bozmasın)."""
    from src import kuzey_testi as kz

    out = {}
    for t in tarihler:
        canli = {k: g for k, g in gunluk.items()
                 if len(g) and g.index[0] <= t and g.index[-1] >= t - pd.Timedelta(days=SON_VERI_GUN)}
        df = kz.kesit_isaretli(t, canli, endeks, pay, mali, sektor)
        if len(df):
            out[t] = df
            print(f"[bilgi] {t.date()}: {len(df)} hisse, değerlenen %{df['pahalilik'].notna().mean()*100:.0f}, "
                  f"alım adayı {int(df['al'].sum())}", file=sys.stderr)
    return out


def giris_listeleri(kesitler: dict) -> tuple[dict, dict]:
    g1, g2 = {}, {}
    for t, df in kesitler.items():
        likit = df["likit"].astype(bool) if "likit" in df else pd.Series(True, index=df.index)
        g1[t] = list(df.index[likit & pd.to_numeric(df["pahalilik"], errors="coerce").notna()])
        al = df[df["al"].astype(bool)].sort_values("potansiyel", ascending=False)
        g2[t] = list(al.index[:G2_ADET])
    return g1, g2


def calistir(kesitler: dict, gunluk: dict, tufe, endeks, nakit, bitis, adet: int = RASTGELE_ADET) -> dict:
    tarihler = sorted(t for t in kesitler if t <= bitis)
    f = Fiyatlar(gunluk)
    pahalilik = {t: pd.to_numeric(kesitler[t]["pahalilik"], errors="coerce") for t in tarihler}
    g1, g2 = giris_listeleri(kesitler)
    pozlar: dict[tuple[str, int], list[Pozisyon]] = {}
    for grup, liste in (("G1", g1), ("G2", g2)):
        for H in UFUKLAR:
            ps = []
            for i0, t in enumerate(tarihler):
                for kod in liste.get(t, []):
                    p = pozisyon_kur(kod, i0, H, grup, tarihler, f, pahalilik, tufe, endeks, nakit, g2)
                    if p is not None:
                        ps.append(p)
            pozlar[(grup, H)] = ps
            print(f"[bilgi] {grup} {H} ay: {len(ps)} pozisyon", file=sys.stderr)
    sonuc = {}
    for (grup, H), ps in pozlar.items():
        for kural in KURALLAR:
            if kural == "T":
                continue
            for yer in YERLER:
                sonuc[(grup, H, kural, yer)] = degerlendir(ps, kural, yer, adet)
    gecen = {}
    for grup in GIRISLER:
        for kural in KURALLAR:
            if kural == "T":
                continue
            for yer in YERLER:
                d = [sonuc.get((grup, H, kural, yer)) for H in UFUKLAR]
                gecen[(grup, kural, yer)] = bool(all(x and x["gecti"] for x in d))
    return {"tarihler": tarihler, "pozlar": pozlar, "sonuc": sonuc, "gecen": gecen,
            "bas": tarihler[0] if tarihler else BASLANGIC, "bit": bitis,
            "degerleme_yok": float(np.mean([p.degerleme_yok for p in pozlar.get(("G1", 12), [])] or [np.nan]))}


# ----------------------------------------------------------------- rapor
def _y(v, isaret=True) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "–"
    return f"%{v*100:+.0f}" if isaret else f"%{v*100:.0f}"


def _tablo(s: dict, grup: str, H: int, yer: str) -> list[str]:
    L = ["| Kural | Ortalama | Ortanca | TÜFE'yi açık farkla yenme | BIST 100'ü yenme | Erken çıkış | "
         "Ort. tutma (ay) | Çıkıştan sonra hisse (ortalama / ortanca) | 1. yarı fark | 2. yarı fark | "
         "Rastgele zamanlama yüzdeliği | Bu ufukta ölçüt |",
         "|" + "---|" * 12]
    t = None
    for kural in KURALLAR:
        if kural == "T":
            continue
        d = s["sonuc"].get((grup, H, kural, yer))
        if not d:
            continue
        if t is None:
            t = d["taban"]
            L.append(f"| T: {KURALLAR['T']} | {_y(t['ort'])} | {_y(t['ortanca'])} | {_y(t['tufe_acik'], False)} | "
                     f"{_y(t['bist_yenme'], False)} | – | {t['ort_tutma']:.1f} | – | – | – | – | – |")
        o, yr, rz = d["ozet"], list(d["yarilar"].values()), d["rastgele"]
        L.append(f"| {kural}: {KURALLAR[kural]} | {_y(o['ort'])} | {_y(o['ortanca'])} | {_y(o['tufe_acik'], False)} | "
                 f"{_y(o['bist_yenme'], False)} | {_y(o['erken_cikis'], False)} | {o['ort_tutma']:.1f} | "
                 f"{_y(o['kacan_ort'])} / {_y(o['kacan_ortanca'])} | {_y(yr[0])} | {_y(yr[1])} | "
                 f"{_y(rz['yuzdelik'], False) if rz else '–'} | {'✅' if d['gecti'] else '❌'} |")
    return L


def ornekler(s: dict, n: int = 20) -> pd.DataFrame:
    """G2, 12 ay, fon: D1 ve Z1 çıkışları; çıkış ile tutmak arasındaki farkın en büyükleri."""
    ps = s["pozlar"].get(("G2", 12), [])
    sat = []
    for p in ps:
        for kural in ("Z1", "D1"):
            k = p.cikis[kural]
            if k < p.ufuk:
                sat.append({"Kural": kural, "Hisse": p.kod, "Alım": f"{p.giris:%m.%Y}", "Çıkış ayı": k,
                            "Çıkışta": _y(p.v[k] - 1), "Kural sonucu (fon)": _y(p.sonuc(kural, "fon")),
                            "12 ay tutsaydı": _y(p.v[p.ufuk] - 1),
                            "_fark": p.sonuc(kural, "fon") - (p.v[p.ufuk] - 1)})
    if not sat:
        return pd.DataFrame()
    d = pd.DataFrame(sat)
    d = d.reindex(d["_fark"].abs().sort_values(ascending=False).index).head(n)
    return d.drop(columns="_fark")


def rapor(s: dict) -> str:
    L = [f"# Kâr alma çıkışı: zirvede mi, adil değerden uzaklaşınca mı? ({date.today():%d.%m.%Y})", "",
         "Bilgi amaçlıdır, yatırım tavsiyesi değildir. Kurallar ve ölçüt sonuçlara bakılmadan önce yazıldı "
         "(config/on_kayit.yaml, cikis_testi, 10.12.2026). Canlı kurallar değişmedi. Stop yok: her kural yalnızca "
         f"pozisyon kârdayken (getiri, aynı dönemin TÜFE'sini en az {KARDA_FARK*100:.0f} puan geçmişken) çıkar.", "",
         f"Giriş dönemi: {s['bas']:%m.%Y}'den, ufku {s['bit']:%d.%m.%Y} sonrasına taşmayan son aya kadar. Her ay kontrol (ayın 15'i), "
         "işlem ertesi açılışta. Adil değer her kontrol gününde o gün açıklanmış bilançoyla, TMS 29 kayıt birimi "
         "düzeltmesiyle hesaplandı (geleceğe bakma yok). Borsadan çıkan paylar dahil (son fiyattan %30 kayıp). "
         "Katılım fonu serisinin başlamadığı aylarda fon getirisi yerine TÜFE kullanıldı.", "",
         f"Elde tutulan aylarda adil değeri hesaplanamayan pay (G1, 12 ay): {_y(s['degerleme_yok'], False)}; "
         "o aylarda değerleme çıkışı (D1, D2, DZ) tetiklenemez.", "",
         "## Özet: ölçütü geçen kural", ""]
    gecen = [k for k, v in s["gecen"].items() if v]
    if gecen:
        for grup, kural, yer in gecen:
            L.append(f"- **{kural}** ({KURALLAR[kural]}), {GIRISLER[grup]}, para {YERLER[yer]}: 6 ve 12 ayda dört "
                     "koşulun hepsini geçti.")
    else:
        L.append("- **Hiçbir kural ön kayıtlı ölçütü geçmedi** (6 ve 12 ayda: ortalama, TÜFE'yi açık farkla yenme, "
                 "iki alt dönem, rastgele zamanlama).")
    L += ["", "Deneme sayısı: 5 kural × 2 giriş × 2 para yeri = 20. %90 eşiğinde şansla birkaç geçiş beklenebilir; "
          "bu yüzden iki ufuk ve iki alt dönem birlikte istendi.", ""]
    for grup in GIRISLER:
        for H in UFUKLAR:
            for yer in YERLER:
                L += [f"## {GIRISLER[grup]} — {H} ay, çıkınca para {YERLER[yer]}", ""]
                L += _tablo(s, grup, H, yer)
                L.append("")
    L += ["## Nasıl okunur", "",
          "- **Ortalama / ortanca:** pozisyon başına ufuk sonundaki toplam getiri (çıkıştan sonra para fonda ya da "
          "yeni hissede).",
          "- **Çıkıştan sonra hisse:** kural sattıktan sonra hisse ufuk sonuna kadar ne yaptı. Pozitif ve yüksekse "
          "kural kazananı erken kesiyor.",
          "- **Yarı farkı:** kuralın ortalaması − tutmanın ortalaması, iki alt dönemde ayrı.",
          "- **Rastgele zamanlama:** aynı ay alınan hisseler arasında çıkış ayları karıştırıldı; kural bu rastgele "
          "çıkışların yüzde kaçından iyi. %90 altı: zamanlama becerisi şanstan ayrışmıyor.", "",
          "## Örnekler (değer alımı, 12 ay, para fonda): kuralın en çok fark yarattığı çıkışlar", ""]
    o = ornekler(s)
    L.append(o.to_markdown(index=False) if len(o) else "Çıkış yok.")
    L += ["", "## Sınırlar", "",
          "- Pay sayısı bugünkü piyasa değerinden geriye taşındı: sonradan bedelli artırım yapan şirketler geçmişte "
          "olduğundan pahalı görünebilir; bu, değerleme çıkışını gereğinden erken tetikleyebilir.",
          "- Emsal F/K tek seferlik kârı içerir (düzeltilmiş F/K skora alınmadı); adil değer modelleri bazı "
          "hisselerde çok ayrışır. Adil değerin kendisi geçmiş testte rastgele seçimi geçmemişti.",
          "- Bankalar ve sigortalar mali arşivde yok; mali arşiv 2017'de başladığı için test 2019'dan başlıyor "
          "(yaklaşık 6 yıl, tek bir yüksek enflasyon dönemi).",
          "- Aylık kontrol: ay içinde zirve yapıp dönen hissede çıkış bir sonraki kontrol gününe kalır."]
    L += ["", s.get("kilit", "")]
    return "\n".join(L)


# ----------------------------------------------------------------- ana akış
def main() -> int:
    from concurrent.futures import ThreadPoolExecutor

    import borsapy as bp

    from src import dogruluk as dg
    from src import evren, tms29, veri
    from src import evren_gecmisi as eg
    from src import kuzey_testi as kz
    from src import temel_test as tt
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    tms29.yukle()
    kurallar = kurallari_oku()
    bugun = pd.Timestamp(date.today())
    acik = dg.kilit_acik_mi(TEST_ADI)
    if acik:
        dg.kilit_acilisi_kaydet(TEST_ADI)
    bitis = bugun if acik else min(GELISTIRME_BITIS, dg.kilit_tarihi() - pd.Timedelta(days=1))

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
    gunluk = {k: kz._kes(g, bitis) for k, g in gunluk.items()}
    gunluk = {k: g for k, g in gunluk.items() if len(g) > 0}
    endeks = endeks[endeks.index <= bitis]

    tarihler = kz.kontrol_tarihleri(BASLANGIC, bitis)
    adaylar: set[str] = set()
    for t in tarihler:
        tutar = {}
        for k, g in gunluk.items():
            gg = g[g.index <= t].tail(126)
            if len(gg) > 60 and g.index[-1] >= t - pd.Timedelta(days=SON_VERI_GUN):
                tutar[k] = float((gg["Close"] * gg["Volume"]).mean())
        adaylar |= set(sorted(tutar, key=lambda k: -np.nan_to_num(tutar[k]))[:kz.IZLEME_LIKIT])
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

    _, _, karsilastirma, _, enflasyon = veri_hazirla({**kurallar["geri_test"], "evren_endeks": "XU030"})
    nakit = next((s for a, s in karsilastirma.items() if a.startswith("Katılım fonu")), None)
    if nakit is None:
        print("[uyari] katılım fonu serisi yok; fon yerine TÜFE kullanılır", file=sys.stderr)

    kesitler = kesitleri_hazirla(tarihler, gunluk, endeks, pay, mali, sektor)
    s = calistir(kesitler, gunluk, enflasyon, endeks, nakit, bitis)
    s["kilit"] = dg.kilit_md(TEST_ADI, acik)
    metin = rapor(s)
    yol = KOK / "raporlar" / f"cikis_testi_{date.today().isoformat()}.md"
    yol.parent.mkdir(exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
