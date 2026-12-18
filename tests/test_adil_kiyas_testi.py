import numpy as np
import pandas as pd

from src import adil_kiyas_testi as ak


def _idx(n):
    return pd.date_range("2020-01-03", periods=n, freq="W-FRI")


def test_bosluk_sonrasi_degisim_sayilir():
    k = pd.DataFrame({"A": [10.0, np.nan, np.nan, 4.0, 4.4]}, index=_idx(5))
    eski = ak.eski_getiri(k).fillna(0.0)
    yeni = ak.bosluklu_getiri(k).fillna(0.0)
    assert eski["A"].iloc[3] == 0.0                      # eski motor durmadaki düşüşü kaybediyordu
    assert abs(yeni["A"].iloc[3] + 0.6) < 1e-12          # 10 -> 4 = -%60
    assert abs(yeni["A"].iloc[4] - 0.1) < 1e-12
    assert yeni["A"].iloc[1] == 0.0 and yeni["A"].iloc[2] == 0.0


def test_ilk_fiyattan_once_getiri_yok_ve_sinir():
    k = pd.DataFrame({"A": [np.nan, 10.0, 30.0], "B": [1.0, np.nan, 50.0]}, index=_idx(3))
    y = ak.bosluklu_getiri(k)
    assert pd.isna(y["A"].iloc[0])
    assert y["A"].iloc[2] == 1.5                          # olağan hafta sınırı +%150
    assert y["B"].iloc[2] == 3.0                          # boşluk sonrası sınır +%300


def test_adil_rastgele_kalibi_korur():
    t = _idx(1)[0]
    secim = {t: {"X1": 0.1, "X2": 0.1, "Y1": 0.1}}
    l30 = {t: {"X1", "X2", "X3", "X4"}}
    h30 = {t: ["X1", "X2", "X3", "X4"]}
    hd = {t: ["Y1", "Y2", "Y3"]}
    rng = np.random.default_rng(1)
    for _ in range(20):
        r = ak.adil_rastgele(secim, h30, hd, l30, rng)[t]
        assert sum(1 for k in r if k in l30[t]) == 2 and len(r) == 3
        assert all(abs(v - 0.1) < 1e-12 for v in r.values())


def test_sinif():
    assert ak.sinif(0.96).startswith("aday") and ak.sinif(0.92).startswith("izlemede") and ak.sinif(0.5).startswith("elenir")
