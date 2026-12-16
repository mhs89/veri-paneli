import numpy as np
import pandas as pd

from src import adil_test as at
from src import on_filtre_testi as oft


def test_ek_kayma_bantlari():
    assert oft.ek_kayma(60e6) == 0.0
    assert oft.ek_kayma(30e6) == 0.006
    assert oft.ek_kayma(15e6) == 0.012
    assert oft.ek_kayma(5e6) == 0.020
    assert oft.ek_kayma(None) == 0.020


def test_portfoy_ek_maliyet_yoksa_ayni_varsa_dusuk():
    idx = pd.date_range("2020-01-03", periods=10, freq="W-FRI")
    R = pd.DataFrame({"A": 0.01, "B": 0.0}, index=idx)
    nakit = pd.Series(0.0, index=idx)
    s = {idx[0]: ["A", "B"]}
    p0 = at.portfoy(R, s, nakit)
    p1 = at.portfoy(R, s, nakit, ek_maliyet={idx[0]: {}})
    p2 = at.portfoy(R, s, nakit, ek_maliyet={idx[0]: {"B": 0.02}})
    assert np.allclose(p0.values, p1.values)
    assert p2.iloc[-1] < p0.iloc[-1]


def test_liste_ve_rastgele_ekle():
    df = pd.DataFrame({"skor": [4.0, 3.6, 3.0, 4.2], "spek": [False, False, False, True],
                       "bicak": [False, True, False, False]}, index=list("ABCD"))
    assert oft.liste(df, list("ABCD")) == ["A"]
    assert oft.liste(df, list("ABCD"), bicak=False) == ["A", "B"]
    assert oft.liste(df, list("ABCD"), spek=None) == ["D", "A"]
    rng = np.random.default_rng(0)
    harita = {"X": "s1", "Y": "s1", "Z": "s2", "E": "s1"}
    r = oft.rastgele_ekle(["A"], ["E"], ["X", "Z"], harita, rng, True)
    assert r == ["A", "X"]
    assert len(oft.rastgele_ekle(["A"], ["E", "F"], ["X"], harita, rng, False)) == 2


def test_reel_carpan():
    e = pd.Series([100.0, 110.0, 121.0], index=pd.date_range("2020-01-03", periods=3, freq="W-FRI"))
    assert abs(oft.reel_carpan(e, e.index[0]) - 1.21) < 1e-9
