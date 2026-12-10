import numpy as np
import pandas as pd

from src import kuzey_testi as kz
from src import tms29


def _gunluk(fiyat_aylik: dict, bas="2019-01-01", bit="2021-12-31"):
    """Her hisse için günlük fiyat: verilen (ay başı -> fiyat) noktaları arasında sabit."""
    gun = pd.bdate_range(bas, bit)
    out = {}
    for kod, noktalar in fiyat_aylik.items():
        s = pd.Series(np.nan, index=gun)
        for t, f in noktalar.items():
            s[s.index >= pd.Timestamp(t)] = f
        s = s.ffill().bfill()
        out[kod] = pd.DataFrame({"Open": s, "Close": s, "Volume": 1000.0})
    return out


def _kesit(t, satirlar: dict):
    df = pd.DataFrame(satirlar).T
    for k, v in {"al": False, "bozulma": False, "pahali": False, "ort_ustu": True, "potansiyel": 0.0}.items():
        if k not in df:
            df[k] = v
    df["al"] = df["al"].astype(bool)
    df["potansiyel"] = df["potansiyel"].astype(float)
    return df


def _tarihler(bas="2019-04-15", n=24):
    return kz.kontrol_tarihleri(pd.Timestamp(bas), pd.Timestamp(bas) + pd.DateOffset(months=n - 1))


def test_isaretle_alim_bozulma_pahali():
    df = pd.DataFrame({
        "potansiyel": [0.3, 0.3, 0.1, 0.3, np.nan],
        "net_ttm": [10, 10, 10, -1, 10], "reel_faaliyet": [0.1, -0.1, 0.1, 0.1, -0.2],
        "reel_net": [0.1, 0.1, 0.1, 0.1, -0.1], "net_borc_favok": [1, 1, 1, 1, 1],
        "m_fk": [0.3, 0.3, 0.1, 0.3, -0.7], "m_pddd": [0.3, 0.3, 0.1, 0.3, -0.6], "m_fd_favok": [np.nan] * 5,
        "m_fd_satis": [np.nan] * 5, "m_kendi_pddd": [np.nan] * 5, "m_kendi_fd_favok": [np.nan] * 5,
    }, index=list("ABCDE"))
    d = kz.isaretle(df)
    assert list(d["al"]) == [True, False, False, False, False]
    assert list(d["bozulma"]) == [False, False, False, True, True]
    # E: fiyat adil değerin 2 katından fazla (alt eleme olmadan medyan −%65)
    assert list(d["pahali"]) == [False, False, False, False, True]


def test_likit_disi_alinmaz():
    df = pd.DataFrame({"potansiyel": [0.3], "net_ttm": [1], "reel_faaliyet": [0.1], "reel_net": [0.1],
                       "net_borc_favok": [1], "likit": [False]}, index=["A"])
    assert not kz.isaretle(df)["al"].iloc[0]


def _senaryo_pahali():
    tar = _tarihler()
    gunluk = _gunluk({"A": {"2019-01-01": 10, "2019-06-01": 30}, "B": {"2019-01-01": 10}})
    kes = {}
    for i, t in enumerate(tar):
        a = {"al": i == 0, "potansiyel": 0.5 if i == 0 else -0.6, "pahali": i >= 3, "ort_ustu": i < 6}
        kes[t] = _kesit(t, {"A": a, "B": {"al": False}})
    return tar, gunluk, kes


def test_k1_trend_surerken_tutar_bozulunca_satar_k2_hemen_satar():
    tar, gunluk, kes = _senaryo_pahali()
    k1 = kz.simule(kes, gunluk, "K1", tar[-1])
    k2 = kz.simule(kes, gunluk, "K2", tar[-1])
    assert len(k1.islemler) == 1 and k1.islemler[0].cikis == tar[6]
    assert "trend" in k1.islemler[0].neden
    assert k2.islemler[0].cikis == tar[3]
    assert abs(k1.islemler[0].getiri - 2.0) < 1e-9          # 10 -> 30
    # 10 yerden biri 3 katına çıktı: portföy 1 + 2/10
    assert abs(k1.deger.iloc[-1] - 1.2) < 1e-9


def test_bilanco_bozulunca_satar_ve_k3_12_ay_tutar():
    tar = _tarihler()
    gunluk = _gunluk({"A": {"2019-01-01": 10, "2019-09-01": 8}})
    kes = {t: _kesit(t, {"A": {"al": i == 0, "potansiyel": 0.3, "bozulma": i == 2}}) for i, t in enumerate(tar)}
    k1 = kz.simule(kes, gunluk, "K1", tar[-1])
    assert k1.islemler[0].cikis == tar[2] and k1.islemler[0].neden == "bilanço bozuldu"
    k3 = kz.simule(kes, gunluk, "K3", tar[-1])
    assert k3.islemler[0].cikis == tar[12] and k3.islemler[0].neden == "12 ay doldu"


def test_bos_yer_katilim_fonunda_bekler():
    tar = _tarihler(n=13)
    gunluk = _gunluk({"A": {"2019-01-01": 10}})
    kes = {t: _kesit(t, {"A": {"al": False}}) for t in tar}
    fon = pd.Series(np.linspace(1.0, 1.3, len(tar)), index=tar)
    s = kz.simule(kes, gunluk, "K1", tar[-1], nakit=fon)
    assert abs(s.deger.iloc[-1] - 1.3) < 1e-9


def test_rastgele_yol_tek_aday_varsa_stratejiyle_ayni():
    tar, gunluk, kes = _senaryo_pahali()
    s = kz.simule(kes, gunluk, "K1", tar[-1])
    havuz = {t: ["A"] for t in tar}
    r = kz.rastgele_yol(s.islemler, tar, havuz, gunluk, tar[-1], np.random.default_rng(0))
    assert np.allclose(r.values, s.deger.values)
    k = kz.rastgele_kiyas(s, tar, {t: ["A", "B"] for t in tar}, gunluk, tar[-1], adet=50)
    assert k["adet"] == 50 and k["strateji"] >= k["rastgele_medyan"]


def test_rastgele_sektor_icinden_secer():
    tar, gunluk, kes = _senaryo_pahali()
    gunluk["C"] = gunluk["B"].copy()
    s = kz.simule(kes, gunluk, "K1", tar[-1], sektor=pd.Series({"A": "X", "B": "Y", "C": "Y"}))
    s.islemler[0].sektor = "Y"
    havuz = {t: ["A", "B", "C"] for t in tar}
    r = kz.rastgele_yol(s.islemler, tar, havuz, gunluk, tar[-1], np.random.default_rng(0),
                        sektor=pd.Series({"A": "X", "B": "Y", "C": "Y"}))
    assert abs(r.iloc[-1] - 1.0) < 1e-9     # B ve C hiç değişmiyor


def test_reel_buyume_tufe_ile():
    tms29.ayarla({"2019Q4": 100.0, "2020Q4": 120.0})
    try:
        v = {"faaliyet": {"2019Q4": 100.0, "2020Q4": 126.0}}
        assert abs(kz.reel_buyume(v, "faaliyet", 2020, 4) - 0.05) < 1e-9
        v = {"faaliyet": {"2019Q4": -10.0, "2020Q4": 5.0}}
        assert kz.reel_buyume(v, "faaliyet", 2020, 4) == 1.0
    finally:
        tms29.ayarla(None)
    assert kz.reel_buyume({"faaliyet": {"2019Q4": 1.0, "2020Q4": 2.0}}, "faaliyet", 2020, 4) is None


def test_kayan_getiri_ve_ozet():
    tar = _tarihler(n=25)
    d = pd.Series(np.linspace(1, 2, len(tar)), index=tar)
    k = kz.kayan_getiriler(d, 12)
    assert len(k) == 13 and k.iloc[0] > 0
    tufe = pd.Series(np.linspace(1, 1.1, len(tar)), index=tar)
    o = kz.ozet(kz.Sonuc(d), {"TÜFE": tufe, "BIST 100": tufe})
    assert o["12 ay TÜFE'yi yenme"] == 1.0 and o["12 ay yenme: BIST 100"] == 1.0
    assert o["Yıllık reel"] > 0
    assert "Ölçü" in kz.ozet_tablosu({"K1": o})


def test_kes_borsadan_cikma_isaretini_kaldirir():
    g = _gunluk({"A": {"2019-01-01": 1}})["A"]
    g.attrs["borsadan_cikti"] = True
    k = kz._kes(g, pd.Timestamp("2020-01-01"))
    assert k.index[-1] <= pd.Timestamp("2020-01-01") and "borsadan_cikti" not in k.attrs


def _mali(rng, olcek):
    v = {k: {} for k in ("satis", "brut", "faaliyet", "amortisman", "vergi_oncesi", "net", "cfo", "fcf",
                         "varlik", "donen", "kvy", "nakit", "fin_borc", "ozkaynak")}
    for y in range(2015, 2022):
        buyume = 1 + rng.normal(0.15, 0.2)
        for c in range(1, 5):
            q = olcek * buyume ** (y - 2015)
            k = f"{y}Q{c}"
            for kalem, oran in (("satis", 1.0), ("brut", 0.3), ("faaliyet", 0.15), ("amortisman", -0.03),
                                ("vergi_oncesi", 0.14), ("net", 0.1), ("cfo", 0.12), ("fcf", 0.06)):
                v[kalem][k] = q * oran * c          # yıl başından birikimli
            for kalem, oran in (("varlik", 4.0), ("donen", 2.0), ("kvy", 1.0), ("nakit", 0.5), ("fin_borc", 0.8),
                                ("ozkaynak", 2.0)):
                v[kalem][k] = q * oran
    return v


def test_uctan_uca_sentetik_veriyle_rapor():
    from src import kuzey_testi as kz

    rng = np.random.default_rng(3)
    gun = pd.bdate_range("2016-01-01", "2021-06-30")
    gunluk, mali, pay = {}, {}, {}
    for i in range(30):
        kod = f"H{i:02d}"
        f = 10 * np.exp(np.cumsum(rng.normal(0.0006, 0.02, len(gun))))
        gunluk[kod] = pd.DataFrame({"Open": f, "Close": f, "Volume": 1e5 * (1 + i)}, index=gun)
        mali[kod] = _mali(rng, 100 + 10 * i)
        pay[kod] = 50.0
    endeks = pd.Series(np.exp(np.cumsum(rng.normal(0.0005, 0.01, len(gun)))), index=gun)
    tufe = pd.Series(np.exp(np.arange(len(gun)) * 0.15 / 252), index=gun)
    tms29.ayarla({f"{y}Q{c}": float(np.exp((y - 2015 + c / 4) * 0.15)) for y in range(2014, 2023) for c in range(1, 5)})
    try:
        sektor = pd.Series({k: "S1" if int(k[1:]) % 2 else "S2" for k in gunluk})
        tar = kz.kontrol_tarihleri(pd.Timestamp("2019-04-15"), pd.Timestamp("2020-12-31"))
        s = kz.calistir(tar, gunluk, endeks, pay, mali, sektor, {"TÜFE": tufe, "BIST 100": endeks}, None,
                        pd.Timestamp("2020-12-31"), adet=10, kaydet=False)
    finally:
        tms29.ayarla(None)
    assert s["kapsama"] > 0.5
    s.update(cikan=0, kilit="")
    metin = kz.rapor(s)
    assert "Sonuç tablosu" in metin and "R2" in metin


def test_seri_kayan_bos_kiyas_hata_vermez():
    t = pd.DatetimeIndex([pd.Timestamp("2020-01-15")])
    assert kz.seri_kayan(pd.Series(dtype=float), t, 6).empty
