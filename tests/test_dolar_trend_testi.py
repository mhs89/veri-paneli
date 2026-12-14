import pandas as pd

from src import dolar_trend_testi as dt


def test_ay_sonu_durumu_gecikmeli():
    idx = pd.date_range("2020-01-03", periods=80, freq="W-FRI")
    s = pd.Series(100.0, index=idx)
    s.iloc[60:] = 50.0   # sert düşüş
    d = dt.ay_sonu_durumu(s, idx)
    ilk = d[d].index[0]
    ay_son = s.iloc[60:].groupby([s.index[60:].year, s.index[60:].month]).tail(1).index[0]
    assert ilk > ay_son and not d.iloc[:60].any()


def test_simule_yariya_iner_ve_doner():
    idx = pd.date_range("2020-01-03", periods=10, freq="W-FRI")
    vg = pd.DataFrame({"hisse": -0.1, "altin": 0.0, "fon": 0.0, "usd": 0.0}, index=idx)
    h = {idx[0]: {"hisse": 1.0, "altin": 0.0, "fon": 0.0}}
    tam = dt.simule(vg, h, idx[0], idx[-1])
    acik = pd.Series(True, index=idx)
    yari = dt.simule(vg, h, idx[0], idx[-1], durum=acik)
    assert yari.iloc[-1] > tam.iloc[-1]


def test_sinif():
    assert dt.sinif(True, 0.96) == "CANLIYA ADAY"
    assert dt.sinif(True, 0.92).startswith("İZLEMEDE")
    assert dt.sinif(False, 0.99) == "ELENİR"
