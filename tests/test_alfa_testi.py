import numpy as np
import pandas as pd

from src import alfa_testi as at
from src import kuzey_testi as kz


def _gunluk(noktalar: dict, bas="2018-01-01", bit="2021-12-31"):
    gun = pd.bdate_range(bas, bit)
    out = {}
    for kod, n in noktalar.items():
        s = pd.Series(np.nan, index=gun)
        for t, f in n.items():
            s[s.index >= pd.Timestamp(t)] = f
        s = s.ffill().bfill()
        out[kod] = pd.DataFrame({"Open": s, "Close": s, "Volume": 1000.0})
    return out


def _tarihler(n=24):
    return kz.kontrol_tarihleri(pd.Timestamp("2019-04-15"), pd.Timestamp("2019-04-15") + pd.DateOffset(months=n - 1))


def _kesit(satirlar: dict):
    df = pd.DataFrame(satirlar).T
    for k, v in {"al": False, "bozulma": False, "pahali": False, "potansiyel": 0.3, "pahalilik": 0.3,
                 "likit_sira": 0}.items():
        if k not in df:
            df[k] = v
    df["al"] = df["al"].astype(bool)
    df["bozulma"] = df["bozulma"].astype(bool)
    for k in ("potansiyel", "pahalilik", "likit_sira"):
        df[k] = df[k].astype(float)
    return df


def _brent(yukari_bitis: str):
    """2018 başından yukari_bitis'e kadar yükselen, sonra düşen haftalık seri."""
    idx = pd.date_range("2018-01-05", "2021-12-31", freq="W-FRI")
    tepe = pd.Timestamp(yukari_bitis)
    v = [50 + (i if d <= tepe else (idx.get_indexer([tepe], method="pad")[0] - (i - idx.get_indexer([tepe], method="pad")[0]) * 2))
         for i, d in enumerate(idx)]
    return pd.Series(np.maximum(v, 1.0), index=idx, dtype=float)


def test_surucu_lehte_yon_ve_sektor():
    s = {"BZ=F": _brent("2019-12-31")}
    assert at.surucu_lehte(s, "Kimya, petrol, plastik", pd.Timestamp("2019-06-15")) is True
    assert at.surucu_lehte(s, "Ulaştırma", pd.Timestamp("2019-06-15")) is False
    assert at.surucu_lehte(s, "Kimya, petrol, plastik", pd.Timestamp("2020-09-15")) is False
    assert at.surucu_lehte(s, "Gıda, içecek", pd.Timestamp("2019-06-15")) is None
    assert at.surucu_lehte({}, "Kimya, petrol, plastik", pd.Timestamp("2019-06-15")) is None


def test_surucu_gelecegi_gormez():
    s = {"BZ=F": _brent("2019-12-31")}
    t = pd.Timestamp("2019-06-15")
    kesik = {"BZ=F": s["BZ=F"][s["BZ=F"].index <= t]}
    assert at.surucu_lehte(s, "Kimya, petrol, plastik", t) == at.surucu_lehte(kesik, "Kimya, petrol, plastik", t)


def test_alfa_en_yuksek_potansiyeli_ve_likit_30u_secer():
    tar = _tarihler(3)
    gunluk = _gunluk({"A": {"2018-01-01": 10}, "B": {"2018-01-01": 10}, "C": {"2018-01-01": 10}})
    kes = {t: _kesit({"A": {"al": True, "potansiyel": 0.3, "likit_sira": 0},
                      "B": {"al": True, "potansiyel": 0.6, "likit_sira": 40},     # likit 30 dışında
                      "C": {"al": True, "potansiyel": 0.4, "likit_sira": 5}}) for t in tar}
    s = at.alfa_simule(kes, gunluk, "A2", tar[-1])
    assert [i.kod for i in s.islemler] == ["C"]


def test_alfa_adil_degerde_ve_surucu_donunce_satar():
    tar = _tarihler(24)
    gunluk = _gunluk({"P": {"2018-01-01": 10, "2019-08-01": 12}, "G": {"2018-01-01": 10}})
    sektor = pd.Series({"P": "Kimya, petrol, plastik", "G": "Gıda, içecek"})
    seriler = {"BZ=F": _brent("2019-12-31")}
    kes = {}
    for t in tar:
        kes[t] = _kesit({"P": {"al": True, "potansiyel": 0.5, "likit_sira": 0},
                         "G": {"al": True, "potansiyel": 0.25, "likit_sira": 1}})
    # A1: P alınır (Brent lehte), Brent dönünce satılır, yerine G
    s1 = at.alfa_simule(kes, gunluk, "A1", tar[-1], sektor=sektor, seriler=seriler)
    assert s1.islemler[0].kod == "P" and s1.islemler[0].neden == "sürücü aleyhe döndü"
    assert s1.islemler[1].kod == "G"
    # A2: sürücüye bakmaz, P tutulur
    s2 = at.alfa_simule(kes, gunluk, "A2", tar[-1], sektor=sektor, seriler=seriler)
    assert [i.kod for i in s2.islemler] == ["P"]
    # A3: yalnız sürücüsü lehte -> Brent dönünce boş kalır (G'nin sürücüsü yok)
    s3 = at.alfa_simule(kes, gunluk, "A3", tar[-1], sektor=sektor, seriler=seriler)
    assert [i.kod for i in s3.islemler] == ["P"]
    # adil değere ulaşınca satış
    kes2 = {t: _kesit({"P": {"al": True, "potansiyel": 0.5, "pahalilik": (0.3 if t < tar[5] else -0.1)}}) for t in tar}
    s4 = at.alfa_simule(kes2, gunluk, "A2", tar[-1], sektor=sektor)
    assert s4.islemler[0].neden == "adil değere ulaştı" and s4.islemler[0].cikis == tar[5]


def test_birlestir_agirlik_ve_dengeleme():
    idx = pd.date_range("2020-01-15", periods=3, freq="MS") + pd.Timedelta(days=14)
    a = pd.Series([1.0, 2.0, 2.0], index=idx)
    k = pd.Series([1.0, 1.0, 1.1], index=idx)
    b = at.birlestir(a, k, 0.35)
    assert abs(b.iloc[1] - 1.35) < 1e-9
    assert abs(b.iloc[2] - 1.35 * (1 + 0.65 * 0.1)) < 1e-9


def test_rastgele_kiyasta_yanlilik_yok():
    """Rastgele fiyatlı sahte evrende strateji = rastgele seçim; yüzdelik ortalaması ~%50 olmalı."""
    rng = np.random.default_rng(5)
    tar = _tarihler(30)
    gun = pd.bdate_range("2018-01-01", "2022-06-30")
    kodlar = [f"H{i}" for i in range(20)]
    gunluk = {}
    for k in kodlar:
        s = pd.Series(10 * np.exp(np.cumsum(rng.normal(0, 0.02, len(gun)))), index=gun)
        gunluk[k] = pd.DataFrame({"Open": s, "Close": s, "Volume": 1000.0})
    yuzdelik = []
    for deneme in range(12):
        kes = {}
        for t in tar:
            pot = rng.uniform(0, 1, len(kodlar))
            kes[t] = _kesit({k: {"al": pot[i] > 0.6, "potansiyel": pot[i], "pahalilik": rng.uniform(-0.3, 0.6),
                                 "bozulma": rng.uniform() < 0.05, "likit_sira": i}
                             for i, k in enumerate(kodlar)})
        a = at.alfa_simule(kes, gunluk, "A2", tar[-1])
        k1 = kz.simule(kes, gunluk, "K1", tar[-1])
        r = at.rastgele_kiyas(a, k1, sorted(kes), at.alfa_havuzu(kes), kz.havuzlar(kes), gunluk, tar[-1],
                              adet=40, tohum=deneme)
        yuzdelik.append(r["birlesik"]["yuzdelik"])
    assert 0.25 < np.mean(yuzdelik) < 0.75


def test_rapor_uretilir():
    tar = _tarihler(14)
    gunluk = _gunluk({"A": {"2018-01-01": 10, "2019-10-01": 13}, "B": {"2018-01-01": 10}})
    kes = {t: _kesit({"A": {"al": True, "potansiyel": 0.5}, "B": {"al": True, "potansiyel": 0.3, "likit_sira": 1}})
           for t in tar}
    tufe = pd.Series(np.linspace(100, 130, len(gunluk["A"])), index=gunluk["A"].index)
    kiyas = {"TÜFE": tufe, "BIST 100": gunluk["B"]["Close"]}
    s = at.calistir(tar, gunluk, None, {}, {}, pd.Series({"A": "Gıda, içecek", "B": "Ticaret"}), kiyas, None,
                    tar[-1], {}, adet=5, kaydet=False, kesitler=kes)
    s["kilit"] = ""
    metin = at.rapor(s)
    assert "Alfa işlemleri (A1)" in metin and "Sonuç:" in metin
