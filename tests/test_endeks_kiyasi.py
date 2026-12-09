import numpy as np
import pandas as pd

from src import endeks_kiyasi as ek


def _seri(haftalik_getiri, bas="2019-01-04", n=400):
    idx = pd.date_range(bas, periods=n, freq="W-FRI")
    return pd.Series(np.cumprod(np.full(n, 1 + haftalik_getiri)), index=idx)


def test_her_zaman_onde_olan_strateji_olcutu_gecer():
    s, e = _seri(0.01), _seri(0.005)
    tufe = _seri(0.004)
    t = ek.kiyas(s, {"BIST 100": e, "BIST 30": e}, tufe, pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
    assert set(t["Endeks"]) == {"BIST 100", "BIST 30"} and set(t["Ufuk"]) == {"6 ay", "12 ay"}
    assert (t["Yendiği oran"] == 1.0).all() and t["Ölçüt"].all() and (t["Ortalama fark"] > 0).all()
    assert (t["Hedefi tutmadığı pencere"] == 0).all()     # haftalık %1 ile hedef hep tutuyor
    assert "✅" in ek.md(t) and "4 endeks-ufuk kıyasının 4" in ek.ozet(t)


def test_hedef_tutmadiginda_yenme_orani():
    s, e = _seri(0.001), _seri(0.0)          # endeksten iyi ama enflasyonun gerisinde
    tufe = _seri(0.004)
    t = ek.kiyas(s, {"BIST 50": e}, tufe, pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
    r = t[t["Ufuk"] == "12 ay"].iloc[0]
    assert r["Hedefi tutmadığı pencere"] == r["Pencere"] and r["Hedef tutmadığında yendiği oran"] == 1.0


def test_pencereler_ve_eksik_endeks():
    idx = pd.date_range("2020-01-03", "2021-12-31", freq="W-FRI")
    p = ek.pencereler(idx, pd.Timestamp("2020-01-01"), pd.Timestamp("2020-12-31"), 6)
    assert len(p) == 7 and p[0][0] == idx[0]
    s = _seri(0.01)
    kisa = _seri(0.0, bas="2024-01-05", n=50)   # 2024'te başlayan endeks: önceki pencereler atlanır
    t = ek.kiyas(s, {"BIST 50": kisa}, None, pd.Timestamp("2020-01-01"), pd.Timestamp("2025-12-31"))
    assert t["Pencere"].max() < 20
    assert ek.md(pd.DataFrame()) == "Endeks verisi alınamadı."
