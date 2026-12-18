import numpy as np
import pandas as pd

from src import sepet_endeks_testi as se


def _idx(n):
    return pd.date_range("2015-01-02", periods=n, freq="W-FRI")


def test_olcek_duzelt_bolme():
    s = pd.Series([1000.0, 1100.0, 11.0, 12.0], index=_idx(4))
    d, say = se.olcek_duzelt(s)
    assert say == 1
    assert abs(d.iloc[1] - 11.0) < 1e-9 and abs(d.iloc[0] - 10.0) < 1e-9


def test_ucret_dus_yillik():
    s = pd.Series(100.0, index=_idx(53))
    u = se.ucret_dus(s, 0.02)
    assert abs(u.iloc[-1] / u.iloc[0] - 0.98) < 1e-6


def test_bootstrap_ayni_seri_sifir():
    rng = np.random.default_rng(1)
    s = pd.Series(np.cumprod(1 + rng.normal(0.003, 0.03, 300)), index=_idx(300))
    b = se.fazla_bootstrap(s, s, s.index[0], s.index[-1], tekrar=200)
    assert abs(b["fazla"]) < 1e-12 and b["alt"] <= 0 <= b["ust"] + 1e-12
    assert se.karar_metni(b) == "geçmiyor"
