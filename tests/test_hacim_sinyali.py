import numpy as np
import pandas as pd

from src import hacim_sinyali as hs


def test_rastgele_zamanlama_oran_ve_gecis_ayni():
    poz = np.array([0, 0, 1, 1, 1, 0, 1, 1, 0, 0, 0, 1], dtype=float)
    rng = np.random.default_rng(1)
    for _ in range(20):
        r = hs.rastgele_zamanlama(poz, rng)
        assert len(r) == len(poz)
        assert r.sum() == poz.sum()
        assert np.abs(np.diff(r)).sum() == np.abs(np.diff(poz)).sum()
        assert r[0] == poz[0]


def test_sinyal_ve_gecikme():
    idx = pd.bdate_range("2014-01-01", periods=400)
    kap = pd.Series(np.linspace(100, 200, 400), index=idx)
    hac = pd.Series(np.where(np.arange(400) % 2, 2.0, 1.0), index=idx)
    s1, s0 = hs.sinyaller(kap, hac)
    assert not s0.iloc[:199].any() and s0.iloc[250:].all()
    assert (s1 <= s0).all() and s1.iloc[250:].any() and not s1.iloc[250:].all()
    p = hs.pozisyon(s0)
    assert s0.iloc[199] and p.iloc[200] == 0 and p.iloc[201] == 1


def test_maliyet_ve_yillik():
    idx = pd.bdate_range("2020-01-01", periods=4)
    poz = pd.Series([0.0, 1.0, 1.0, 0.0], index=idx)
    r = hs.strateji_getirisi(poz, pd.Series(0.01, index=idx), pd.Series(0.0, index=idx))
    assert np.isclose(r.iloc[1], 0.01 - hs.MALIYET) and np.isclose(r.iloc[3], -hs.MALIYET)
    assert np.isclose(hs.yillik(pd.Series([0.0] * 252)), 0.0)
