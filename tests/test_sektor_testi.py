import numpy as np
import pandas as pd

from src import sektor_testi as st


def _veri(n=120):
    idx = pd.date_range("2019-01-04", periods=n, freq="W-FRI")
    rng = np.random.default_rng(1)
    g = pd.DataFrame(rng.normal(0, 0.02, (n, 9)), index=idx, columns=[f"H{i}" for i in range(9)])
    g[["H0", "H1", "H2"]] += 0.02          # güçlü sektör
    harita = {f"H{i}": ("Güçlü" if i < 3 else ("Orta" if i < 6 else "Zayıf")) for i in range(9)}
    return idx, g, harita


def test_sepet_ve_momentum_guclu_sektoru_secer():
    idx, g, harita = _veri()
    sek = st.sepetler(g, harita)
    assert set(sek.columns) == {"Güçlü", "Orta", "Zayıf"}
    st.N_SEKTOR = 1
    try:
        s = st.secimler(sek, pd.DataFrame(index=idx), [idx[60], idx[100]], "momentum")
        assert all(v == ["Güçlü"] for v in s.values())
        v = st.deger(sek, s)
        assert v.iloc[-1] > 1.0
    finally:
        st.N_SEKTOR = 3


def test_makro_puani_beta_yonu():
    idx, g, harita = _veri()
    sek = st.sepetler(g, harita)
    r = np.random.default_rng(2).normal(0.005, 0.01, len(idx))
    dolar = pd.Series(np.exp(np.cumsum(r)), index=idx)
    sek["Güçlü"] = dolar.pct_change().fillna(0) * 2       # dolarla birlikte yükselen sektör
    p = st.makro_puani(sek, pd.DataFrame({"dolar": dolar}), idx[-1])
    assert p.idxmax() == "Güçlü"
