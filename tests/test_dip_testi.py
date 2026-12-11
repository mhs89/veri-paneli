import numpy as np
import pandas as pd

from src import dip_testi as dt
from src import kuzey_testi as kz


def _g(d, bas="2018-01-01", bit="2021-12-31"):
    gun = pd.bdate_range(bas, bit)
    out = {}
    for kod, n in d.items():
        s = pd.Series(np.nan, index=gun)
        for t, f in n.items():
            s[s.index >= pd.Timestamp(t)] = f
        s = s.ffill().bfill()
        out[kod] = pd.DataFrame({"Open": s, "Close": s, "High": s * 1.01, "Low": s * 0.99, "Volume": 1000.0})
    return out


def test_dip_isaretle():
    df = pd.DataFrame({"potansiyel": [0.4, 0.4, 0.2, 0.4, 0.4], "reel_faaliyet": [-0.3, 0.1, -0.3, -0.3, -0.3],
                       "net_ttm": [1, 1, 1, -1, 1], "net_borc_favok": [1, 1, 1, 1, 4],
                       "pahalilik": [0.4, 0.4, 0.2, -0.1, 0.4]}, index=list("ABCDE"))
    d = dt.dip_isaretle(df)
    assert list(d["al"]) == [True, False, False, False, False]
    assert list(d["bozulma"]) == [False, False, False, True, False]
    assert list(d["pahali"]) == [False, False, False, True, False]


def test_d1_adil_degerde_satar_d2_12_ay_tutar():
    tar = kz.kontrol_tarihleri(pd.Timestamp("2019-04-15"), pd.Timestamp("2021-03-15"))
    gunluk = _g({"A": {"2018-01-01": 10, "2019-08-01": 15}})
    kes = {t: pd.DataFrame({"potansiyel": [0.4], "reel_faaliyet": [-0.2], "net_ttm": [1.0], "net_borc_favok": [1.0],
                            "pahalilik": [0.4 if t < pd.Timestamp("2019-09-01") else -0.05], "likit": [True]},
                           index=["A"]) for t in tar}
    kes = {t: dt.dip_isaretle(df) for t, df in kes.items()}
    s1 = kz.simule(kes, gunluk, dt.SIMULE["D1"], tar[-1])
    assert s1.islemler[0].cikis == pd.Timestamp("2019-09-15")
    s2 = kz.simule(kes, gunluk, dt.SIMULE["D2"], tar[-1])
    assert s2.islemler[0].cikis == pd.Timestamp("2020-04-15")


def test_teknik_teyit_dusen_hisseyi_bekletir():
    t = pd.Timestamp("2020-06-15")
    gun = pd.bdate_range("2019-01-01", "2020-12-31")
    yuk = pd.Series(np.linspace(10, 20, len(gun)), index=gun)
    dus = pd.Series(np.linspace(20, 10, len(gun)), index=gun)
    gunluk = {k: pd.DataFrame({"Open": s, "Close": s, "High": s * 1.01, "Low": s * 0.99, "Volume": 1.0})
              for k, s in (("Y", yuk), ("D", dus))}
    endeks = pd.Series(100.0, index=gun)
    df = pd.DataFrame({"al": [True, True]}, index=["Y", "D"])
    x = dt.teknik_teyit(df, gunluk, endeks, t)
    assert bool(x.at["Y", "al"]) and not bool(x.at["D", "al"])


def test_rapor():
    tar = kz.kontrol_tarihleri(pd.Timestamp("2019-04-15"), pd.Timestamp("2020-06-15"))
    gunluk = _g({"A": {"2018-01-01": 10, "2019-10-01": 13}, "B": {"2018-01-01": 10}})
    kes = {t: pd.DataFrame({"potansiyel": [0.4, 0.35], "reel_faaliyet": [-0.2, -0.1], "net_ttm": [1.0, 1.0],
                            "net_borc_favok": [1.0, 1.0], "pahalilik": [0.4, 0.3], "likit": [True, True]},
                           index=["A", "B"]) for t in tar}
    tufe = pd.Series(np.linspace(100, 130, len(gunluk["A"])), index=gunluk["A"].index)
    endeks = gunluk["B"]["Close"]
    s = dt.calistir(tar, gunluk, endeks, {}, {}, pd.Series({"A": "Ticaret", "B": "Ticaret"}),
                    {"TÜFE": tufe, "BIST 100": endeks}, None, tar[-1], adet=5, kaydet=False, kesitler=kes)
    m = dt.rapor(s)
    assert "Ön kayıtlı ölçüt (D1)" in m and "Ön kayıtlı ölçüt (D3" in m and "(D4" in m and "İşlemler (D1)" in m


def test_donus_isaretle():
    df = pd.DataFrame({"potansiyel": [0.4, 0.4, 0.4, 0.2], "reel_faaliyet": [0.1, 0.1, -0.1, 0.1],
                       "reel_faaliyet_onceki": [-0.2, 0.05, -0.2, -0.2], "net_ttm": [1, 1, 1, 1],
                       "net_borc_favok": [1, 1, 1, 1], "pahalilik": [0.4] * 4}, index=list("ABCD"))
    assert list(dt.donus_isaretle(df)["al"]) == [True, False, False, False]


def test_bos_kiyas_serisi_cokertmez():
    # 10.12.2026: bir kıyas serisi (TÜFE ya da katılım fonu) boş indi, özet ~70 dk sonra çöktü
    gun = pd.date_range("2019-04-15", "2021-12-15", freq="MS") + pd.Timedelta(days=14)
    d = pd.Series(np.linspace(1, 2, len(gun)), index=gun)
    endeks = pd.Series(np.linspace(100, 150, len(gun)), index=gun)
    o = kz.ozet(kz.Sonuc(d), {"TÜFE": pd.Series(dtype=float), "BIST 100": endeks, "Katılım fonu": kz.BOS_SERI})
    assert o["12 ay yenme: BIST 100"] is not None
    assert "12 ay TÜFE'yi yenme" not in o and "12 ay yenme: Katılım fonu" not in o
    assert kz.seri_kayan(pd.Series(dtype=float), gun, 6).empty


def test_kiyas_eksikleri():
    gun = pd.date_range("2020-01-01", periods=5, freq="D")
    tam = pd.Series(1.0, index=gun)
    assert dt.kiyas_eksikleri({"TÜFE": tam, "BIST 100": tam, "Katılım fonu": tam}) == []
    assert dt.kiyas_eksikleri({"TÜFE": kz.BOS_SERI, "BIST 100": tam}) == ["TÜFE", "Katılım fonu"]
