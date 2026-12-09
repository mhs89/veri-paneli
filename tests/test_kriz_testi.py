import numpy as np
import pandas as pd

from src import kriz_testi as kt


def _veri():
    idx = pd.bdate_range("2019-01-01", periods=700)
    e = np.full(len(idx), 100.0)
    e[400:410] = np.linspace(100, 70, 10)      # çöküş
    e[410:440] = 70
    e[440:] = np.linspace(70, 110, len(idx) - 440)
    rng = np.random.default_rng(0)
    endeks = pd.Series(e * (1 + rng.normal(0, 0.003, len(idx))), index=idx)
    dolar = pd.Series(10.0, index=idx)
    dolar.iloc[400:] = 11.0                    # kur şoku aynı gün
    return endeks, dolar


def test_alarm_cokuste_yanar_ve_sonra_geri_alir():
    endeks, dolar = _veri()
    s = kt.sinyaller(endeks, dolar, None)
    d = kt.alarm_durumu(s, endeks)
    assert not d.iloc[:399].any()
    assert d.iloc[400:420].any()
    assert not d.iloc[-1]
    ep = kt.epizotlar(d, endeks)
    assert len(ep) >= 1 and ep["Sonuç"].iloc[0].startswith("doğru")


def test_simule_siginak_ve_maliyet():
    idx = pd.bdate_range("2020-01-01", periods=5)
    g = pd.DataFrame({"hisse": [0, -0.1, -0.1, 0.0, 0.0], "altin": [0, 0.01, 0.01, 0, 0], "fon": 0.0}, index=idx)
    w = pd.Series([0.0] * 5, index=idx)
    v = kt.simule(w, g, {"altin": 1.0})
    assert v.iloc[-1] > 1.0


def test_karar_olcutu():
    o = pd.DataFrame([{"Strateji": "A", "Yıllık getiri": 0.30, "En büyük düşüş": -0.30},
                      {"Strateji": "K", "Yıllık getiri": 0.295, "En büyük düşüş": -0.20}])
    d = pd.DataFrame({"Dönem": ["x", "y"], "A": [0.1, 0.2], "K": [0.15, 0.2]})
    assert kt.karar(o, d, "K", "A")["kullan"]
    o.loc[1, "En büyük düşüş"] = -0.28
    assert not kt.karar(o, d, "K", "A")["kullan"]
