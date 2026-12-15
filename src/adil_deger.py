"""Adil değer, finansal sağlık puanı ve "ipuçları": hesap ve geçmiş testi (8 Ara 2026, kullanıcı isteği).

Soru: Investing Pro'daki gibi "adil değer", "sağlık puanı" ve "Pro ipuçları" bizde yapılabilir mi, ve
adil değerin altında görünen hisseler 6-12 ayda enflasyonu açık farkla yendi mi?

Kurallar sonuca bakılmadan önce sabitlendi (aşağıdaki sabitler). Tüm veriler o gün bilinenlerdir
(src/temel_test.py ile aynı altyapı: o günkü en likit 100 hisse, açıklanmış son bilanço, ertesi gün açılışta alım).

ADİL DEĞER (Investing Pro yöntemine benzer: birden çok modelin özeti, aşırı uçlar atılır)
  Emsal çarpan modelleri (sektördeki diğer likit hisselerin medyan çarpanı; sektörde 5'ten az hisse varsa tüm evren):
    1. F/K        -> adil piyasa değeri = emsal F/K × son 12 ay net kâr
    2. PD/DD      -> emsal PD/DD × özkaynak
    3. FD/FAVÖK   -> emsal FD/FAVÖK × FAVÖK − net borç
    4. FD/Satış   -> emsal FD/Satış × satış − net borç
  Kendi geçmişine dönüş modelleri (hissenin son 3 yıl, çeyreklik medyan çarpanı; en az 6 gözlem):
    5. Kendi PD/DD geçmişi, 6. Kendi FD/FAVÖK geçmişi
  Bir modelin sonucu fiyata göre +%100'ün üstünde veya −%60'ın altındaysa güvenilmez sayılıp atılır
  (Investing Pro da aynı tür eleme yapar). Kalan en az 2 modelin MEDYANI adil değerdir.
  İndirgenmiş nakit akışı (DCF) modeli YOK: ücretsiz kaynakta geçmiş tarihli kâr tahmini yok ve %30-40'lık TL
  iskonto oranında sonuç neredeyse tamamen varsayıma bağlı. Bankalar/sigortalar: mali tablo arşivinde finans
  şirketi kalemleri yok; bu testte yer almazlar (canlıda ROE'ye dayalı PD/DD modeli ayrıca önerilir).

SAĞLIK PUANI (1-5; Investing Pro "Financial Health" alt başlıkları; her ölçüt likit evren içinde yüzdelik sıra)
  Göreceli değer: F/K, PD/DD, FD/FAVÖK (düşük iyi)       Momentum: 6 aylık göreceli güç
  Nakit akışı: serbest nakit akışı verimi, nakit dönüşümü  Kârlılık: ROE, ROIC, FAVÖK marjı
  Büyüme: satış ve net kâr büyümesi (yıllık, son 12 ay; sıralama kesitsel olduğu için enflasyon herkes için aynı)
  Puan = 1 + 4 × (grup sıralarının ortalaması).

İPUÇLARI: önceden tanımlı evet/hayır kuralları (IPUCLARI). Her biri için "ipucu çıkan hisseler evrene göre
ne yaptı" ölçülür.

BAŞARI ÖLÇÜTÜ (önceden): adil değer potansiyeli en yüksek %20, 12 ayda
  (a) likit evrenden ortalama en az 5 puan fazla getiri, (b) dönemlerin en az %60'ında evrenden iyi,
  (c) enflasyonu yenme oranı evrenden yüksek, (d) TMS 29 öncesi ve sonrası farkın ikisi de negatif değil.
  Bunların hepsi tutmazsa adil değer KARAR kuralına girmez, arayüzde yalnızca bilgi olarak gösterilebilir.

SONUÇ (08.12.2026, raporlar/adil_deger_testi_2026-12-08.md): adil değer ve sağlık puanı ölçütü GEÇMEDİ
(adil değer en ucuz %20: 12 ayda evrene göre −1 puan, dönemlerin %47'sinde evrenden iyi). Kullanıcı kararı:
adil değer hisse sayfasında ayrı sekmede YALNIZCA BİLGİ olarak gösterilir (canli_adil_deger), puanı ve kuralları
değiştirmez. Ipuçlarından hiçbiri tutarlılık ölçütünü geçmediği için karar kuralına girmez.

    python -m src.adil_deger            -> raporlar/adil_deger_testi_<tarih>.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src import temel_test as tt

KOK = Path(__file__).resolve().parent.parent
SEKTOR_MIN = 5
GECMIS_CEYREK = 12
GECMIS_MIN = 6
UC_UST, UC_ALT = 1.0, -0.6
MODEL_MIN = 2
UCUZ_ESIK = 0.20          # "adil değerin altında" sayılmak için en az %20 potansiyel

MODELLER = {
    "m_fk": "Emsal F/K",
    "m_pddd": "Emsal PD/DD",
    "m_fd_favok": "Emsal FD/FAVÖK",
    "m_fd_satis": "Emsal FD/Satış",
    "m_kendi_pddd": "Kendi PD/DD geçmişi",
    "m_kendi_fd_favok": "Kendi FD/FAVÖK geçmişi",
}

SAGLIK_GRUPLARI = {
    "Göreceli değer": [("fk", False), ("pddd", False), ("fd_favok", False)],
    "Momentum": [("gg26", True)],
    "Nakit akışı": [("fcf_verimi", True), ("nakit_donusumu", True)],
    "Kârlılık": [("roe", True), ("roic", True), ("favok_marji", True)],
    "Büyüme": [("satis_buyume", True), ("kar_buyume", True)],
}


# ----------------------------------------------------------------- tek hisse büyüklükleri
def buyuklukler(v: dict, y: int, c: int, pdg: float | None) -> dict:
    """Adil değer modellerinin ihtiyaç duyduğu tutarlar (son 12 ay / dönem sonu)."""
    net, satis = tt.ttm(v, "net", y, c), tt.ttm(v, "satis", y, c)
    faal, amort = tt.ttm(v, "faaliyet", y, c), tt.ttm(v, "amortisman", y, c)
    favok = faal + abs(amort) if faal is not None and amort is not None else None
    borc, nakit = tt._deger(v, "fin_borc", y, c), tt._deger(v, "nakit", y, c)
    net_borc = borc - nakit if borc is not None and nakit is not None else None
    y0, c0 = tt.onceki(y, c, 4)
    satis0, net0 = tt.ttm(v, "satis", y0, c0), tt.ttm(v, "net", y0, c0)
    pdg = pdg if pdg and pdg > 0 else None
    fd = pdg + net_borc if pdg and net_borc is not None else None
    return {
        "pdg": pdg, "net_ttm": net, "satis_ttm": satis, "favok_ttm": favok, "net_borc": net_borc,
        "ozkaynak_d": tt._deger(v, "ozkaynak", y, c),
        "fd_satis": fd / satis if fd and satis and satis > 0 else None,
        "favok_marji": favok / satis if favok is not None and satis and satis > 0 else None,
        "satis_buyume": satis / satis0 - 1 if satis and satis0 and satis0 > 0 else None,
        "kar_buyume": (net - net0) / abs(net0) if net is not None and net0 else None,
    }


def kendi_gecmisi(v: dict, g: pd.DataFrame, pay: float, t: pd.Timestamp) -> dict:
    """Hissenin son 3 yıldaki (çeyreklik) medyan PD/DD ve FD/FAVÖK'ü; her nokta o gün bilinenle."""
    pddd, fdf = [], []
    if not pay or pd.isna(pay):
        return {"kendi_pddd": None, "kendi_fd_favok": None}
    for k in range(1, GECMIS_CEYREK + 1):
        tk = t - pd.Timedelta(days=91 * k)
        kap = g["Close"][g.index <= tk]
        if kap.empty or (tk - kap.index[-1]).days > 10:
            continue
        pdg = float(kap.iloc[-1]) * pay
        y, c = tt.aciklanmis_son_ceyrek(tk.date())
        b = buyuklukler(v, y, c, pdg)
        if b["ozkaynak_d"] and b["ozkaynak_d"] > 0:
            pddd.append(pdg / b["ozkaynak_d"])
        if b["favok_ttm"] and b["favok_ttm"] > 0 and b["net_borc"] is not None:
            fdf.append((pdg + b["net_borc"]) / b["favok_ttm"])
    return {"kendi_pddd": float(np.median(pddd)) if len(pddd) >= GECMIS_MIN else None,
            "kendi_fd_favok": float(np.median(fdf)) if len(fdf) >= GECMIS_MIN else None}


# ----------------------------------------------------------------- adil değer (kesit üzerinde)
def _emsal_medyan(df: pd.DataFrame, sutun: str, sektor: pd.Series) -> pd.Series:
    """Her hisse için kendisi hariç sektör medyanı (sektörde < SEKTOR_MIN geçerli değer varsa tüm evren)."""
    s = pd.to_numeric(df[sutun], errors="coerce")
    s = s.where(s > 0)
    sonuc = {}
    for kod in df.index:
        es = s[(sektor == sektor.get(kod)) & (s.index != kod)].dropna() if pd.notna(sektor.get(kod)) else pd.Series(dtype=float)
        if len(es) < SEKTOR_MIN:
            es = s[s.index != kod].dropna()
        sonuc[kod] = float(es.median()) if len(es) else np.nan
    return pd.Series(sonuc)


def _oz_potansiyel(adil_pdg: pd.Series, pdg: pd.Series) -> pd.Series:
    return (adil_pdg / pdg - 1).where((adil_pdg > 0) & (pdg > 0))


def adil_deger_hesapla(df: pd.DataFrame, sektor: pd.Series | None = None) -> pd.DataFrame:
    """df sütunları: pdg, net_ttm, ozkaynak_d, favok_ttm, satis_ttm, net_borc, fk, pddd, fd_favok, fd_satis,
    kendi_pddd, kendi_fd_favok. Model potansiyelleri (m_*), adil_pdg ve potansiyel sütunlarını ekler."""
    df = df.copy()
    sektor = (sektor if sektor is not None else pd.Series(np.nan, index=df.index)).reindex(df.index)
    pdg = pd.to_numeric(df["pdg"], errors="coerce")
    nb = pd.to_numeric(df["net_borc"], errors="coerce")
    net, oz = pd.to_numeric(df["net_ttm"], errors="coerce"), pd.to_numeric(df["ozkaynak_d"], errors="coerce")
    favok, satis = pd.to_numeric(df["favok_ttm"], errors="coerce"), pd.to_numeric(df["satis_ttm"], errors="coerce")
    net, oz, favok, satis = net.where(net > 0), oz.where(oz > 0), favok.where(favok > 0), satis.where(satis > 0)

    df["m_fk"] = _oz_potansiyel(_emsal_medyan(df, "fk", sektor) * net, pdg)
    df["m_pddd"] = _oz_potansiyel(_emsal_medyan(df, "pddd", sektor) * oz, pdg)
    df["m_fd_favok"] = _oz_potansiyel(_emsal_medyan(df, "fd_favok", sektor) * favok - nb, pdg)
    df["m_fd_satis"] = _oz_potansiyel(_emsal_medyan(df, "fd_satis", sektor) * satis - nb, pdg)
    df["m_kendi_pddd"] = _oz_potansiyel(pd.to_numeric(df.get("kendi_pddd"), errors="coerce") * oz, pdg)
    df["m_kendi_fd_favok"] = _oz_potansiyel(
        pd.to_numeric(df.get("kendi_fd_favok"), errors="coerce") * favok - nb, pdg)

    m = df[list(MODELLER)].astype(float)
    m = m.where((m <= UC_UST) & (m >= UC_ALT))
    df["model_sayisi"] = m.notna().sum(axis=1)
    df["potansiyel"] = m.median(axis=1).where(df["model_sayisi"] >= MODEL_MIN)
    df["adil_pdg"] = pdg * (1 + df["potansiyel"])
    # Belirsizlik: modeller arası yayılım (en yüksek − en düşük potansiyel)
    df["belirsizlik"] = (m.max(axis=1) - m.min(axis=1)).where(df["model_sayisi"] >= MODEL_MIN)
    return df


# ----------------------------------------------------------------- sağlık puanı ve ipuçları
def saglik_puani(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    gruplar = []
    for ad, olcutler in SAGLIK_GRUPLARI.items():
        siralar = [tt._sira(df[s], iyi) for s, iyi in olcutler if s in df]
        grup = pd.concat(siralar, axis=1).mean(axis=1) if siralar else pd.Series(np.nan, index=df.index)
        df[f"saglik_{ad}"] = 1 + 4 * grup
        gruplar.append(grup)
    g = pd.concat(gruplar, axis=1)
    df["saglik"] = (1 + 4 * g.mean(axis=1)).where(g.notna().sum(axis=1) >= 4)
    return df


def _ust(s, oran=0.2):
    s = pd.to_numeric(s, errors="coerce")
    return s.rank(pct=True) > 1 - oran


def _alt(s, oran=0.2):
    s = pd.to_numeric(s, errors="coerce")
    return s.rank(pct=True) <= oran


def _n(df, s):
    return pd.to_numeric(df[s], errors="coerce") if s in df else pd.Series(np.nan, index=df.index)


# (metin, olumlu mu, kural)
IPUCLARI = {
    "dusuk_pddd": ("Düşük piyasa değeri / defter değeri (evrenin en ucuz %20'si)", True,
                   lambda d: _alt(_n(d, "pddd").where(_n(d, "pddd") > 0))),
    "dusuk_fk": ("Kazancına göre ucuz: düşük F/K (en ucuz %20, kârlı)", True,
                 lambda d: _alt(_n(d, "fk").where(_n(d, "fk") > 0))),
    "guclu_fcf": ("Güçlü serbest nakit akışı verimi (en yüksek %20)", True,
                  lambda d: _ust(_n(d, "fcf_verimi")) & (_n(d, "fcf_verimi") > 0)),
    "net_nakit": ("Net nakit pozisyonunda (nakdi finansal borcundan fazla)", True, lambda d: _n(d, "net_borc") < 0),
    "yuksek_roe": ("Yüksek özkaynak kârlılığı (en yüksek %20)", True, lambda d: _ust(_n(d, "roe"))),
    "hizli_buyume": ("Satışlar evrenden hızlı büyüyor (en hızlı %20)", True, lambda d: _ust(_n(d, "satis_buyume"))),
    "guclu_momentum": ("Son 6 ayda endeksten güçlü (en iyi %20)", True, lambda d: _ust(_n(d, "gg26"))),
    "adil_alti": ("Adil değerinin en az %20 altında", True, lambda d: _n(d, "potansiyel") >= UCUZ_ESIK),
    "kar_dusuyor": ("Net kâr bir yıl öncesine göre düşüyor", False, lambda d: _n(d, "kar_buyume") < 0),
    "yuksek_borc": ("Borç yüksek: net borç / FAVÖK 3'ün üzerinde", False, lambda d: _n(d, "net_borc_favok") > 3),
    "nakde_donmuyor": ("Kâr nakde dönmüyor (faaliyet nakit akışı kârın yarısından az)", False,
                       lambda d: (_n(d, "nakit_donusumu") < 0.5) & (_n(d, "net_ttm") > 0)),
    "zayif_momentum": ("Son 6 ayda endeksin belirgin gerisinde (en kötü %20)", False, lambda d: _alt(_n(d, "gg26"))),
    "yuksek_oynaklik": ("Fiyatı çok oynak (en oynak %20)", False, lambda d: _ust(_n(d, "oynaklik"))),
    "adil_ustu": ("Adil değerinin en az %20 üstünde", False, lambda d: _n(d, "potansiyel") <= -UCUZ_ESIK),
}


def ipuclari(satir_df: pd.DataFrame) -> pd.DataFrame:
    """Her ipucu için evet/hayır sütunu (ip_<ad>)."""
    df = satir_df.copy()
    for ad, (_, _, kural) in IPUCLARI.items():
        df[f"ip_{ad}"] = kural(df).fillna(False).astype(bool)
    return df


# ----------------------------------------------------------------- canlı (arayüz için, tek hisse)
CANLI_MIN_HACIM_MN_USD = 1.0
TEST_NOTU = ("Bilgi amaçlıdır, puanı ve kararı etkilemez. 2020-2025 geçmiş testinde adil değerinin altında görünen "
             "hisseler likit evrenden farklı getiri sağlamadı (raporlar/adil_deger_testi_*.md).")
CANLI_MODELLER = {
    "emsal_fk": "Sektör F/K'sı", "emsal_pddd": "Sektör PD/DD'si", "emsal_fd_favok": "Sektör FD/FAVÖK'ü",
    "kendi_fk": "Kendi F/K ortalaması", "kendi_fd_favok": "Kendi FD/FAVÖK ortalaması",
}


def _canli_emsal(evren: pd.DataFrame, kod: str, sutun: str) -> tuple[float | None, int, str]:
    """Kendisi hariç, likit ve pozitif çarpanlı sektör emsallerinin medyanı; az ise likit tüm evren."""
    if sutun not in evren:
        return None, 0, ""
    s = pd.to_numeric(evren[sutun], errors="coerce")
    hacim = pd.to_numeric(evren.get("hacim_3a_mn_usd"), errors="coerce") if "hacim_3a_mn_usd" in evren else None
    gecerli = (s > 0) & (evren.index != kod)
    if hacim is not None:
        gecerli &= hacim >= CANLI_MIN_HACIM_MN_USD
    sektor = evren["sektor"].get(kod) if "sektor" in evren else None
    if sektor is not None and pd.notna(sektor):
        es = s[gecerli & (evren["sektor"] == sektor)]
        if len(es) >= SEKTOR_MIN:
            return float(es.median()), len(es), str(sektor)
    es = s[gecerli]
    return (float(es.median()), len(es), "tüm likit hisseler") if len(es) else (None, 0, "")


def canli_adil_deger(kod: str, evren: pd.DataFrame, fiyat: float | None = None,
                     net_borc_tl: float | None = None) -> dict:
    """Tek hisse için adil değer (arayüzde ayrı sekmede, yalnızca bilgi).

    evren: src.evren.evren_verisi() çıktısı (fk, pddd, fd_favok, fk_tarihsel_ort, fd_favok_tarihsel_ort,
    piyasa_degeri_mn_tl, sektor, hacim_3a_mn_usd). net_borc_tl verilirse FD/FAVÖK modelleri de çalışır
    (bankalarda FD/FAVÖK yoktur, yalnızca F/K ve PD/DD modelleri çalışır).
    Dönüş: potansiyel (medyan), adil_fiyat (fiyat verilirse), modeller listesi, belirsizlik, not.
    """
    sonuc = {"kod": kod, "potansiyel": None, "adil_fiyat": None, "model_sayisi": 0, "belirsizlik": None,
             "modeller": [], "not": TEST_NOTU}
    if evren is None or kod not in evren.index:
        sonuc["neden"] = "Hisse tarama verisinde yok."
        return sonuc
    r = evren.loc[kod]
    sayi = lambda k: (float(r[k]) if k in r and pd.notna(r[k]) else None)
    fk, pddd, fdf = sayi("fk"), sayi("pddd"), sayi("fd_favok")
    pdg = sayi("piyasa_degeri_mn_tl")
    # Fiyat tutarlılığı (eder_denetimi 15.12.2026): çarpanlar ve piyasa değeri verilen fiyata ölçeklenir
    from src import fiyat_olcek
    c_olcek, p_olcek = fiyat_olcek.olcekler(r, fiyat)
    fk, pddd = (fk * c_olcek if fk else fk), (pddd * c_olcek if pddd else pddd)
    pdg = pdg * 1e6 * p_olcek if pdg else None
    nb = net_borc_tl

    def ev_potansiyel(hedef_carpan):
        if not (hedef_carpan and fdf and fdf > 0 and pdg and nb is not None):
            return None
        favok = (pdg / c_olcek + nb) / fdf   # çarpanın hesaplandığı piyasa değeriyle
        adil = hedef_carpan * favok - nb
        return adil / pdg - 1 if adil > 0 else None

    satirlar = []
    for ad, (carpan, emsal_sutun) in {"emsal_fk": (fk, "fk"), "emsal_pddd": (pddd, "pddd")}.items():
        emsal, n, grup = _canli_emsal(evren, kod, emsal_sutun)
        p = emsal / carpan - 1 if emsal and carpan and carpan > 0 else None
        satirlar.append((ad, p, emsal, f"{grup}, {n} hisse" if n else ""))
    emsal, n, grup = _canli_emsal(evren, kod, "fd_favok")
    satirlar.append(("emsal_fd_favok", ev_potansiyel(emsal), emsal, f"{grup}, {n} hisse" if n else ""))
    ort = sayi("fk_tarihsel_ort")
    satirlar.append(("kendi_fk", ort / fk - 1 if ort and ort > 0 and fk and fk > 0 else None, ort, "kendi geçmişi"))
    ort = sayi("fd_favok_tarihsel_ort")
    satirlar.append(("kendi_fd_favok", ev_potansiyel(ort if ort and ort > 0 else None), ort, "kendi geçmişi"))

    gecerli = []
    for ad, p, hedef, aciklama in satirlar:
        kullanildi = p is not None and UC_ALT <= p <= UC_UST
        if p is not None:
            sonuc["modeller"].append({"model": CANLI_MODELLER[ad], "potansiyel": p, "hedef_carpan": hedef,
                                      "emsal": aciklama, "kullanildi": kullanildi})
        if kullanildi:
            gecerli.append(p)
    sonuc["model_sayisi"] = len(gecerli)
    if len(gecerli) >= MODEL_MIN:
        sonuc["potansiyel"] = float(np.median(gecerli))
        sonuc["belirsizlik"] = float(max(gecerli) - min(gecerli))
        if fiyat:
            sonuc["adil_fiyat"] = fiyat * (1 + sonuc["potansiyel"])
    else:
        sonuc["neden"] = "En az 2 model sonucu gerekli; yeterli veri yok."
    return sonuc


# ----------------------------------------------------------------- testler
def dilim_testi(kesitler: dict, gunluk: dict, enf: pd.Series | None, sutun: str, yuksek_iyi: bool,
                gun: int, ileri: dict | None = None) -> dict | None:
    """En iyi %20 / en kötü %20 / evren ortalama ileri getirisi; dönem başına."""
    kayit = []
    for t, df in kesitler.items():
        s = pd.to_numeric(df.get(sutun), errors="coerce").dropna() if sutun in df else pd.Series(dtype=float)
        if len(s) < 25:
            continue
        r = ileri[(t, gun)] if ileri is not None else _ileri(df.index, gunluk, t, gun)
        s = s.reindex(r.index).dropna()
        if len(s) < 25:
            continue
        q = s.rank(pct=True, ascending=yuksek_iyi)
        ust, alt = r[s.index][q > 0.8], r[s.index][q <= 0.2]
        e = tt.seri_getiri(enf, t, gun) if enf is not None else None
        kayit.append({"t": t, "ust": ust.mean(), "alt": alt.mean(), "evren": r.mean(),
                      "ust_enf": (ust > e).mean() if e is not None else np.nan,
                      "evren_enf": (r > e).mean() if e is not None else np.nan,
                      "tms29": bool(df["tms29"].iloc[0]) if "tms29" in df else False})
    return _ozet(kayit)


def _ozet(kayit: list[dict]) -> dict | None:
    if not kayit:
        return None
    k = pd.DataFrame(kayit)
    fark = k["ust"] - k["evren"]
    once, sonra = fark[~k["tms29"]], fark[k["tms29"]]
    return {"Dönem": len(k), "Seçilen ort.": k["ust"].mean(), "En kötü %20": k["alt"].mean(),
            "Likit 100 ort.": k["evren"].mean(), "Evrene göre fark": fark.mean(),
            "Evrenden iyi dönem": (fark > 0).mean(), "Enflasyonu yenen (seçilen)": k["ust_enf"].mean(),
            "Enflasyonu yenen (evren)": k["evren_enf"].mean(),
            "Fark TMS 29 öncesi": once.mean() if len(once) else np.nan,
            "Fark TMS 29 sonrası": sonra.mean() if len(sonra) else np.nan}


def _ileri(kodlar, gunluk, t, gun) -> pd.Series:
    r = {k: tt.ileri_getiri(gunluk[k], t, gun) for k in kodlar if k in gunluk}
    return pd.Series({k: v for k, v in r.items() if v is not None}, dtype=float)


def ipucu_testi(kesitler: dict, gunluk: dict, enf: pd.Series | None, gun: int, ileri: dict) -> pd.DataFrame:
    satirlar = []
    for ad, (metin, olumlu, _) in IPUCLARI.items():
        kayit = []
        for t, df in kesitler.items():
            r = ileri[(t, gun)]
            if len(r) < 25:
                continue
            bayrak = df[f"ip_{ad}"].reindex(r.index).fillna(False)
            sec = r[bayrak.astype(bool)]
            if len(sec) < 3:
                continue
            e = tt.seri_getiri(enf, t, gun) if enf is not None else None
            kayit.append({"t": t, "ust": sec.mean(), "alt": r[~bayrak.astype(bool)].mean(), "evren": r.mean(),
                          "n": len(sec), "ust_enf": (sec > e).mean() if e is not None else np.nan,
                          "evren_enf": (r > e).mean() if e is not None else np.nan,
                          "tms29": bool(df["tms29"].iloc[0])})
        o = _ozet(kayit)
        if o:
            o["Ort. hisse"] = float(np.mean([x["n"] for x in kayit]))
        satirlar.append({"İpucu": metin, "Yön": "olumlu" if olumlu else "olumsuz", **(o or {"Dönem": 0})})
    return pd.DataFrame(satirlar)


def portfoy_tablosu(kesitler: dict, gunluk: dict, kiyas: dict, ileri: dict, n: int = 10) -> pd.DataFrame:
    """Her 6 ayda: adil değere göre en ucuz 10 (kârlı, ≥2 model, potansiyel ≥ %20) ve sağlık puanı en yüksek 10."""
    satirlar = []
    for t, df in kesitler.items():
        if t.month not in (6, 12):
            continue
        aday = df[(df["model_sayisi"] >= MODEL_MIN) & (pd.to_numeric(df["net_ttm"], errors="coerce") > 0)
                  & (df["potansiyel"] >= UCUZ_ESIK)]
        secimler = {"Adil değer": aday.sort_values("potansiyel", ascending=False).index[:n].tolist(),
                    "Sağlık puanı": df["saglik"].dropna().sort_values(ascending=False).index[:n].tolist()}
        r = {"Tarih": t.date()}
        for ad, sec in secimler.items():
            r[f"{ad} hisseler"] = ", ".join(sec)
            for ufuk, gun in (("6 ay", 182), ("12 ay", 365)):
                g = ileri[(t, gun)].reindex(sec).dropna()
                r[f"{ad} {ufuk}"] = float(g.mean()) if len(g) >= 3 else None
        for ufuk, gun in (("6 ay", 182), ("12 ay", 365)):
            tum = ileri[(t, gun)]
            r[f"Likit 100 {ufuk}"] = float(tum.mean()) if len(tum) > 20 else None
            for ad, s in kiyas.items():
                r[f"{ad} {ufuk}"] = tt.seri_getiri(s, t, gun)
        satirlar.append(r)
    return pd.DataFrame(satirlar)


# ----------------------------------------------------------------- rapor
def _y(v):
    return "–" if v is None or pd.isna(v) else f"%{v*100:+.0f}"


def _o(v):
    return "–" if v is None or pd.isna(v) else f"%{v*100:.0f}"


def _tablo_md(df: pd.DataFrame, ilk: str) -> str:
    if df is None or df.empty:
        return "_Veri yok._\n"
    yuzde_getiri = {"Seçilen ort.", "En kötü %20", "Likit 100 ort.", "Evrene göre fark", "Fark TMS 29 öncesi",
                    "Fark TMS 29 sonrası"}
    oran = {"Evrenden iyi dönem", "Enflasyonu yenen (seçilen)", "Enflasyonu yenen (evren)"}
    d = df.copy()
    for c in d.columns:
        if c in yuzde_getiri:
            d[c] = d[c].map(_y)
        elif c in oran:
            d[c] = d[c].map(_o)
        elif c == "Ort. hisse":
            d[c] = d[c].map(lambda v: "–" if pd.isna(v) else f"{v:.0f}")
    return d.to_markdown(index=False) + "\n"


def basari(o: dict | None) -> tuple[bool, list[str]]:
    if not o:
        return False, ["veri yok"]
    kosullar = [
        (o["Evrene göre fark"] >= 0.05, f"evrenden ortalama en az 5 puan fazla ({_y(o['Evrene göre fark'])})"),
        (o["Evrenden iyi dönem"] >= 0.6, f"dönemlerin en az %60'ında evrenden iyi ({_o(o['Evrenden iyi dönem'])})"),
        (o["Enflasyonu yenen (seçilen)"] > o["Enflasyonu yenen (evren)"],
         f"enflasyonu yenme oranı evrenden yüksek ({_o(o['Enflasyonu yenen (seçilen)'])} / "
         f"{_o(o['Enflasyonu yenen (evren)'])})"),
        (not (o["Fark TMS 29 öncesi"] < 0) and not (o["Fark TMS 29 sonrası"] < 0),
         f"TMS 29 öncesi ve sonrası fark negatif değil ({_y(o['Fark TMS 29 öncesi'])} / "
         f"{_y(o['Fark TMS 29 sonrası'])})"),
    ]
    return all(k for k, _ in kosullar), [("✓ " if k else "✗ ") + m for k, m in kosullar]


def rapor(sonuc: dict) -> str:
    from src import evren_gecmisi, tms29

    satir = [f"# Adil değer, sağlık puanı ve ipuçları testi ({date.today().strftime('%d.%m.%Y')})", "",
             "Her tarihte yalnızca o gün açıklanmış bilanço ve o günkü fiyat kullanıldı; evren o tarihteki en likit "
             "100 hisse (finans şirketleri mali tablo arşivinde olmadığı için çoğunlukla dışarıda). Alım ertesi işlem "
             "gününün açılışında, temettü hariç. Kurallar sonuca bakılmadan önce sabitlendi (src/adil_deger.py). "
             "Bilgi amaçlıdır, yatırım tavsiyesi değildir.", "",
             f"Adil değer hesaplanabilen hisse oranı: **{_o(sonuc['kapsama'])}** (dönem ortalaması).", ""]
    for ufuk in ("12 ay", "6 ay"):
        satir += [f"## 1. Adil değer ve sağlık puanı: en iyi %20 ne yaptı? ({ufuk}, 2020-2025)", "",
                  _tablo_md(sonuc[f"ana_{ufuk}"], "Ölçüt"), ""]
    ok, kosullar = basari(sonuc["ana_12 ay_adil"])
    satir += ["### Önceden belirlenen başarı ölçütü (adil değer, 12 ay)", ""] + [f"- {k}" for k in kosullar] + [
        "", f"**Sonuç: {'GEÇTİ' if ok else 'GEÇMEDİ'}.** "
            + ("Karar kuralına eklenmesi 2026 kontrolüyle birlikte değerlendirilebilir." if ok else
               "Adil değer karar kuralına girmez; arayüzde yalnızca bilgi olarak gösterilebilir."), ""]
    ok_s, kosullar_s = basari(sonuc["ana_12 ay_saglik"])
    satir += ["### Aynı ölçüt, sağlık puanı (12 ay)", ""] + [f"- {k}" for k in kosullar_s] + [
        "", f"**Sonuç: {'GEÇTİ' if ok_s else 'GEÇMEDİ'}.**", ""]
    satir += ["## 2. Modeller tek tek (12 ay, potansiyeli en yüksek %20)", "",
              _tablo_md(sonuc["modeller"], "Model"), "",
              "## 3. İpuçları: ipucu çıkan hisseler evrene göre ne yaptı? (12 ay)", "",
              "Olumlu ipucunda fark pozitif, olumsuz ipucunda negatif olmalı.", "",
              _tablo_md(sonuc["ipucu_12"], "İpucu"), "", "### Aynı test, 6 ay", "",
              _tablo_md(sonuc["ipucu_6"], "İpucu"), ""]
    p = sonuc["portfoy"]
    if p is not None and len(p):
        satir += ["## 4. Her 6 ayda bir 10 hisse: adil değere göre en ucuz ve sağlık puanı en yüksek", ""]
        for ufuk in ("6 ay", "12 ay"):
            cols = ["Tarih"] + [c for c in p.columns if c.endswith(ufuk)]
            d = p[cols].copy()
            for c in cols[1:]:
                d[c] = d[c].map(_y)
            d.columns = [c.replace(f" {ufuk}", "") for c in d.columns]
            satir += [f"### {ufuk} sonra", "", d.to_markdown(index=False), ""]
        satir += ["### Seçilen hisseler", "", p[["Tarih", "Adil değer hisseler", "Sağlık puanı hisseler"]]
                  .to_markdown(index=False), ""]
    if sonuc.get("durustluk"):
        satir += [sonuc["durustluk"], ""]
    if sonuc.get("bugun") is not None and len(sonuc["bugun"]):
        satir += ["## 5. Bugün (son bilanço ve fiyatla) adil değere göre en ucuz 15 likit hisse", "",
                  "Bilgi amaçlıdır; test sonucu yukarıdadır.", "", sonuc["bugun"].to_markdown(index=False), ""]
    satir += ["## Sınırlar", "",
              "- Sektör bilgisi bugünkü sektör endeksi üyeliğinden (sektör değiştiren şirket azdır).",
              "- Piyasa değeri = o günkü düzeltilmiş fiyat × bugünkü pay sayısı (bedelli artırımlarda hafif hata).",
              (f"- Borsadan çıkan {sonuc['cikan']} pay bülten arşivinden eklendi (ayrılış getirisi "
               f"%{evren_gecmisi.AYRILIS_GETIRISI*100:.0f}); mali tablosu bulunamayanlar adil değer hesabına giremez."
               if sonuc.get("cikan") else "- Borsadan çıkan şirketler veride yok (hayatta kalma yanılgısı)."),
              f"- {tms29.durum_notu() or 'TMS 29 dönemi hesaplanmadı.'}",
              "- 2024 öncesi tablolar tarihi maliyetli, sonrası enflasyon muhasebeli: 'kendi geçmişi' modelleri bu "
              "geçişte çarpanları karşılaştırılamaz hale getirir; bu yüzden modeller ayrı ayrı da raporlandı.",
              "- DCF ve kurum hedef fiyatları geçmiş tarihli olarak bulunamadığı için test edilemedi.", ""]
    return "\n".join(satir)


def main() -> int:
    from src import tms29

    tms29.yukle()  # TMS 29 dönemi çeyreklik rakamları için TÜFE (ağ yoksa düzeltmesiz)
    import borsapy as bp

    from src import evren, veri
    from src.geri_test import veri_hazirla
    from src.temel_skor import kurallari_oku

    kurallar = kurallari_oku()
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
    from src import evren_gecmisi as eg

    cikan = eg.gunluge_ekle(gunluk, eg.arsiv_oku())   # borsadan çıkanlar (bülten arşivi varsa)
    print(f"[bilgi] borsadan çıkan {len(cikan)} pay evrene eklendi", file=sys.stderr)
    tarihler = tt.test_tarihleri("2020-04-01", bugun.strftime("%Y-%m-%d"))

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
            return kod, (pd_ / float(gunluk[kod]["Close"].iloc[-1])) if pd_ else np.nan
        except Exception:
            return kod, np.nan

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as h:
        mali = dict(zip(adaylar, h.map(lambda k: tt.mali_veri(k, ceyrekler), adaylar)))
        pay = dict(h.map(pay_sayisi, adaylar))
    sektor = pd.Series(evren.sektor_haritasi())

    _, _, karsilastirma, _, enflasyon = veri_hazirla({**kurallar["geri_test"], "evren_endeks": "XU030"})
    kiyas = {"BIST 100": endeks}
    for ad, s in karsilastirma.items():
        if ad.startswith("Katılım fonu") or ad == "Gram altın":
            kiyas[ad] = s
    kiyas["TÜFE"] = enflasyon if enflasyon is not None else pd.Series(dtype=float)

    def kesit_hazirla(t):
        df = tt.kesit(t, gunluk, endeks, pay, mali)
        if df.empty:
            return df
        yy, cc = tt.aciklanmis_son_ceyrek(t.date())
        ek = []
        for kod in df.index:
            pdg = df.at[kod, "kapanis"] * pay.get(kod, np.nan)
            v = mali.get(kod) or {}
            ek.append({"kod": kod, **buyukluk_ve_gecmis(v, gunluk[kod], pay.get(kod), t, yy, cc, pdg)})
        df = df.join(pd.DataFrame(ek).set_index("kod"))
        df = adil_deger_hesapla(df, sektor)
        return ipuclari(saglik_puani(df))

    kesitler = {}
    for t in tarihler:
        df = kesit_hazirla(t)
        if len(df):
            kesitler[t] = df
            print(f"[bilgi] {t.date()}: adil değer dolu %{df['potansiyel'].notna().mean()*100:.0f}", file=sys.stderr)

    ref = {t: df for t, df in kesitler.items() if tt.REFERANS[0] <= t <= tt.REFERANS[1]}
    ileri = {(t, gun): _ileri(df.index, gunluk, t, gun) for t, df in ref.items() for gun in (182, 365)}
    sonuc: dict = {"kapsama": float(np.mean([df["potansiyel"].notna().mean() for df in ref.values()])), "cikan": len(cikan)}
    for ufuk, gun in (("12 ay", 365), ("6 ay", 182)):
        satirlar = []
        for ad, sutun, iyi in (("Adil değer potansiyeli", "potansiyel", True), ("Sağlık puanı", "saglik", True),
                               *[(f"Sağlık: {g}", f"saglik_{g}", True) for g in SAGLIK_GRUPLARI]):
            o = dilim_testi(ref, gunluk, kiyas["TÜFE"], sutun, iyi, gun, ileri)
            satirlar.append({"Ölçüt": ad, **(o or {"Dönem": 0})})
            if sutun == "potansiyel":
                sonuc[f"ana_{ufuk}_adil"] = o
            if sutun == "saglik":
                sonuc[f"ana_{ufuk}_saglik"] = o
        sonuc[f"ana_{ufuk}"] = pd.DataFrame(satirlar).drop(columns=["En kötü %20"], errors="ignore")
    sonuc["modeller"] = pd.DataFrame([{"Model": ad, **(dilim_testi(ref, gunluk, kiyas["TÜFE"], m, True, 365, ileri)
                                                       or {"Dönem": 0})} for m, ad in MODELLER.items()])
    sonuc["ipucu_12"] = ipucu_testi(ref, gunluk, kiyas["TÜFE"], 365, ileri)
    sonuc["ipucu_6"] = ipucu_testi(ref, gunluk, kiyas["TÜFE"], 182, ileri)
    sonuc["portfoy"] = portfoy_tablosu(ref, gunluk, kiyas, ileri)
    from src import dogruluk as dg

    sonuc["durustluk"] = dg.durustluk_bolumu(
        "adil_deger", sonuc["portfoy"], ["Adil değer", "Sağlık puanı"],
        {(t, u): ileri[(t, g)] for (t, g) in ileri for u, gg in (("6 ay", 182), ("12 ay", 365)) if g == gg})

    son_t = max(kesitler) if kesitler else None
    if son_t is not None:
        d = kesitler[son_t]
        d = d[(d["model_sayisi"] >= MODEL_MIN)].sort_values("potansiyel", ascending=False).head(15)
        sonuc["bugun"] = pd.DataFrame({
            "Hisse": d.index, "Fiyat": d["kapanis"].round(2),
            "Adil değer": (d["kapanis"] * (1 + d["potansiyel"])).round(2),
            "Potansiyel": d["potansiyel"].map(_y), "Model": d["model_sayisi"].astype(int),
            "Belirsizlik": d["belirsizlik"].map(_o), "Sağlık": d["saglik"].round(1),
            "Sektör": [sektor.get(k, "–") for k in d.index]})
    metin = rapor(sonuc)
    yol = KOK / "raporlar" / f"adil_deger_testi_{date.today().isoformat()}.md"
    yol.write_text(metin, encoding="utf-8")
    print(metin)
    return 0


def buyukluk_ve_gecmis(v: dict, g: pd.DataFrame, pay, t: pd.Timestamp, y: int, c: int, pdg) -> dict:
    b = buyuklukler(v, y, c, None if pd.isna(pdg) else pdg)
    return {**b, **kendi_gecmisi(v, g, pay, t)}


if __name__ == "__main__":
    raise SystemExit(main())
