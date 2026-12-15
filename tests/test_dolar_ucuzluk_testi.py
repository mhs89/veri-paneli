import numpy as np
import pandas as pd

from src import dolar_ucuzluk_testi as du


def test_endeks_tablosu_ucuz_ve_ileri():
    idx = pd.date_range("2000-01-31", periods=100, freq="ME")
    usd = pd.Series(100.0, index=idx)
    usd.iloc[70:] = 50.0                      # ortalamanın %50 altı
    df = du.endeks_tablosu(usd)
    assert pd.isna(df["ucuz"].iloc[59])       # 60 ay geçmiş yok
    assert df["ucuz"].iloc[60] == False       # noqa: E712
    assert df["ucuz"].iloc[70] == True        # noqa: E712
    assert abs(df["i12"].iloc[50] - 0.0) < 1e-12
    assert abs(df["i12"].iloc[65] - (-0.5)) < 1e-12


def test_fark_ve_kume():
    g = pd.Series([0, 1, 1, 0, 1, 0], dtype=float)
    i = pd.Series([0.0, 0.3, 0.3, 0.0, 0.3, 0.0])
    assert abs(du.fark(g, i) - (0.3 - 0.15)) < 1e-12
    assert du.kume_sayisi(g.astype(bool)) == 2


def test_ucuzluk_ve_sinif():
    idx = pd.date_range("2010-01-01", periods=300, freq="W-FRI")
    k = pd.DataFrame({"A": 10.0, "B": 10.0}, index=idx)
    k.iloc[-1, 0] = 5.0
    usd = pd.Series(1.0, index=idx)
    o = du.ucuzluk(k, usd)
    assert pd.isna(o["A"].iloc[100])
    assert abs(o["A"].iloc[-1] - 0.5) < 1e-12 and abs(o["B"].iloc[-1] - 1.0) < 1e-12
    assert du.sinif(True, 0.96) == "CANLIYA ADAY"
    assert du.sinif(True, 0.92) == "İZLEMEDE"
    assert du.sinif(False, 0.99) == "ELENDİ"


def test_sektor_esli_ayni_sektor():
    rng = np.random.default_rng(0)
    out = du.sektor_esli({1: ["A"]}, {1: ["A", "B", "C"]}, {"A": "x", "B": "x", "C": "y"}, rng)
    assert out[1] == ["B"]
