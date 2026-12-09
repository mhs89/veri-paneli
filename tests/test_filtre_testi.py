import numpy as np
import pandas as pd

from src import filtre_testi as ft
from src import teknik_filtreler as tf

IDX = pd.date_range("2019-01-04", periods=200, freq="W-FRI")


def _panel():
    rng = np.random.default_rng(0)
    k = pd.DataFrame({f"H{i}": 10 * np.exp(np.cumsum(rng.normal(0.003 * (i % 3), 0.04, len(IDX)))) for i in range(12)}, index=IDX)
    v = pd.DataFrame(1000.0, index=IDX, columns=k.columns)
    return k, v


def test_filtreler_bicim():
    k, v = _panel()
    endeks = k.mean(axis=1)
    d = {"k": k, "v": v, "endeks": endeks}
    for ad, f in tf.FILTRELER.items():
        s = f(d)
        assert s.shape == k.shape and s.dtypes.eq(bool).all(), ad


def test_golden_cross_tek_hafta():
    k = pd.DataFrame({"A": np.r_[np.linspace(100, 50, 60), np.linspace(50, 150, 60)]}, index=IDX[:120])
    gc = tf.golden_cross(k)
    assert gc["A"].sum() == 1


def test_seyrelt():
    s = pd.DataFrame({"A": [True] * 30}, index=IDX[:30])
    assert ft.seyrelt(s, 13)["A"].sum() == 3


def test_olaylar_sonraki_acilis():
    k = pd.DataFrame({"A": np.linspace(100, 200, 60)}, index=IDX[:60])
    a = k * 1.01
    s = pd.DataFrame(False, index=k.index, columns=["A"])
    s.iloc[0, 0] = True
    e = pd.Series(np.linspace(100, 110, 60), IDX[:60])
    o = ft.olaylar(s, k, a, e, None, None, ufuk=26, kayma=0.0, komisyon=0.0)
    assert len(o) == 1
    assert abs(o["getiri"].iloc[0] - (k.iat[27, 0] / a.iat[1, 0] - 1)) < 1e-12


def test_calistir_uctan_uca():
    k, v = _panel()
    fiyatlar = {c: pd.DataFrame({"Open": k[c], "Close": k[c], "High": k[c], "Low": k[c], "Volume": v[c]}) for c in k}
    endeks = k.mean(axis=1)
    enf = pd.Series(np.cumprod(np.full(len(IDX), 1.005)), IDX)
    t = ft.calistir(fiyatlar, endeks, enf, enf * 1.0, {"likidite_ilk": 10})
    assert {"Filtre", "Ufuk", "Sinyal"} <= set(t.columns)
    assert t[t["Filtre"].str.startswith("Taban")]["Sinyal"].iloc[0] > 0
    assert "Taban" in ft.rapor(t, IDX[0], IDX[-1], 12, {})


def test_kap_sinyali():
    s = ft.kap_sinyali({"A": [pd.Timestamp("2019-01-09")], "Z": [pd.Timestamp("2019-01-09")]}, IDX[:10], ["A", "B"])
    assert s["A"].sum() == 1 and s.at[IDX[1], "A"] and s["B"].sum() == 0


def test_spekulatif():
    k = pd.DataFrame({"SAKIN": np.linspace(100, 120, 60), "UCAN": np.r_[np.full(30, 10.0), np.linspace(10, 40, 30)]}, index=IDX[:60])
    s = tf.spekulatif(k)
    assert not s["SAKIN"].any() and s["UCAN"].iloc[-1]
