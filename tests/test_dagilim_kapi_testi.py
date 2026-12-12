import numpy as np
import pandas as pd

from src import dagilim_kapi_testi as dk

H = {"hisse": 0.6, "altin": 0.2, "fon": 0.2}


def _vg(n=80):
    idx = pd.date_range("2015-01-02", periods=n, freq="W-FRI")
    return pd.DataFrame({"hisse": 0.01, "altin": 0.0, "fon": 0.002}, index=idx)


def test_kapisiz_ve_kapali_dengeleme():
    vg = _vg()
    t0, t1 = vg.index[0], vg.index[26]
    s, n = dk.simule(vg, {t0: H, t1: H}, None, vg.index[0], vg.index[-1])
    assert n == 0 and s.iloc[0] == 1.0 and s.iloc[-1] > 1
    kapi = pd.Series(True, index=vg.index)
    kapi.iloc[:5] = False                       # ilk dengeleme kapalı: hisse yok, 5. haftada alınır
    sk, nk = dk.simule(vg, {t0: H, t1: H}, kapi, vg.index[0], vg.index[-1])
    assert nk == 1 and sk.iloc[-1] < s.iloc[-1] and sk.iloc[4] < s.iloc[4]
    assert abs(sk.iloc[6] / sk.iloc[5] - s.iloc[6] / s.iloc[5]) < 1e-3   # kapı açılınca aynı dağılım


def test_karar_ve_dusus():
    assert dk.en_buyuk_dusus(pd.Series([1, 2, 1, 3])) == -0.5
    g, kos = dk.karar({"kapili": 0.2, "kapisiz": 0.1}, {"kapili": 0.3, "kapisiz": 0.2}, 0.995)
    assert g and len(kos) == 3
    assert not dk.karar({"kapili": 0.2, "kapisiz": 0.1}, {"kapili": 0.3, "kapisiz": 0.2}, 0.9)[0]
    assert not dk.karar({"kapili": None, "kapisiz": 0.1}, {"kapili": 0.3, "kapisiz": 0.2}, 1.0)[0]
    assert len(dk.kaydir(pd.Series([True, False, True]), 1)) == 3
