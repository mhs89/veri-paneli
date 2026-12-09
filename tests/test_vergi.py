import pandas as pd

from src import vergi


def test_oranlar_varsayilan_ve_ayar():
    o = vergi.oranlar()
    assert o["fon_stopaj"] == 0.175 and o["hisse_alim_satim"] == 0.0 and o["temettu_stopaj"] == 0.15


def test_net_getiri():
    assert abs(vergi.net_getiri(0.40, 0.175) - 0.33) < 1e-12
    s = vergi.net_getiri(pd.Series([0.1, 0.0]), 0.175)
    assert list(s.round(4)) == [0.0825, 0.0]


def test_net_seri():
    f = pd.Series([100.0, 110.0, 121.0], index=pd.date_range("2026-01-01", periods=3))
    n = vergi.net_seri(f, 0.175)
    assert n.iloc[0] == 100.0 and abs(n.iloc[1] - 108.25) < 1e-9
    assert vergi.net_seri(f, 0.0) is f


def test_birlesik_donem_getirisi_vergi():
    from src import birlesik_strateji as b
    kayit = {"dagilim": {"hisse": 0.4, "altin": 0.2, "fon": 0.4}, "mod": "birlesik",
             "hisseler": [{"kod": "AAA", "fiyat": 10.0}],
             "fiyatlar": {"BIST100": 100.0, "altin": 1000.0, "fon": 1.0}}
    g = b.donem_getirisi(kayit, {"AAA": 11.0, "BIST100": 100.0, "altin": 1000.0, "fon": 1.10})
    assert abs(g["strateji_brut"] - (0.4 * 0.1 + 0.4 * 0.1)) < 1e-12
    assert abs(g["strateji"] - (0.4 * 0.1 + 0.4 * 0.1 * 0.825)) < 1e-12
    assert g["sabit"] < g["sabit_brut"]
