import numpy as np
import pandas as pd

from src import kuzey_alimlari as ka


def _g(degerler, bas="2024-01-01"):
    idx = pd.bdate_range(bas, periods=len(degerler))
    s = pd.Series(degerler, index=idx, dtype=float)
    return pd.DataFrame({"Open": s, "Close": s, "Volume": 1000.0})


def test_olay_gunu_fiyat_en_dusuk_en_yuksek():
    g = _g(list(range(100, 400)))
    t, _ = ka.olay_gunu(g, {"pencere": ["2024-03-01", "2024-06-30"], "fiyat": 150, "tur": "al"})
    assert g.loc[t, "Close"] == 150
    t, n = ka.olay_gunu(g, {"pencere": ["2024-03-01", "2024-06-30"], "fiyat": None, "tur": "al"})
    assert t == pd.Timestamp("2024-03-01") and "EN DÜŞÜK" in n
    t, n = ka.olay_gunu(g, {"pencere": ["2024-03-01", "2024-06-28"], "fiyat": None, "tur": "sat"})
    assert t == pd.Timestamp("2024-06-28") and "EN YÜKSEK" in n


def test_teknik_gelecegi_gormez_ve_ileri():
    g = _g(np.linspace(100, 200, 600))
    t = g.index[400]
    a = ka.teknik(g, t)
    b = ka.teknik(g[g.index <= t], t)
    assert a == b and abs(a["zirve52_uzaklik"]) < 1e-9 and a["rsi_haftalik"] > 90
    assert ka.ileri(g, t, 3) > 0 and ka.ileri(g, g.index[-2], 12) is None


def test_olay_satiri_ve_rapor():
    gunluk = {k: _g(np.linspace(100, 100 + 50 * i, 600)) for i, k in enumerate("ABC")}
    t = gunluk["A"].index[400]
    df = pd.DataFrame({"potansiyel": [0.5, 0.2, 0.1], "al": [True, True, False], "reel_faaliyet": [0.1, 0.0, -0.1],
                       "reel_net": [0.1, 0.1, 0.1], "net_borc_favok": [1.0, 2.0, 3.0], "getiri26": [0.1, 0.2, 0.3],
                       "gg26": [0.0, 0.1, 0.2], "ort_ustu": [True, True, True], "likit_sira": [0, 1, 2]},
                      index=list("ABC"))
    df.attrs["gunluk"] = gunluk
    sek = pd.Series({"A": "Kimya, petrol, plastik", "B": "Ticaret", "C": "Ticaret"})
    x = ka.olay_satiri(df, "A", gunluk["A"], t, sek, {})
    assert x["aday_sirasi"] == "1 / 2" and x["surucu"] == "yok" and x["potansiyel_yuzdelik"] == 1.0
    m = ka.rapor([{"olay": {"kod": "A", "tur": "al", "kaynak": "deneme"}, "t": t, "nasil": "tarih verildi",
                   "kapanis": 100.0, "ileri": {3: 0.1, 6: None, 12: None}, "satir": x}])
    assert "Adil değere uzaklık" in m and "A alım" in m
