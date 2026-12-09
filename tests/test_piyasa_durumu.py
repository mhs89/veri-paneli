import numpy as np
import pandas as pd

from src import teknik


def _gunluk(c):
    idx = pd.bdate_range("2024-01-01", periods=len(c))
    c = pd.Series(c, idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0})


def test_piyasa_durumu_dusus_ve_yukselis():
    yukari = _gunluk(np.linspace(100, 200, 400))
    asagi = _gunluk(np.r_[np.linspace(100, 200, 300), np.linspace(200, 140, 100)])
    y, a = teknik.piyasa_durumu(yukari), teknik.piyasa_durumu(asagi)
    assert y["rejim"] == "yukselis" and a["rejim"] == "dusus"
    assert "yeni alım" in a["metin"] and a["degisim_3ay"] < 0
    assert teknik.piyasa_durumu(None)["rejim"] == "bilinmiyor"


def test_teknik_sinyaller():
    k = pd.Series(np.r_[np.linspace(100, 80, 70), np.linspace(80, 130, 10)],
                  pd.date_range("2024-01-05", periods=80, freq="W-FRI"))
    s = teknik.teknik_sinyaller(k)
    assert s["zirve_kirilimi"] and s["golden_cross"]
    duz = pd.Series(np.linspace(130, 100, 80), k.index)
    assert teknik.teknik_sinyaller(duz) == {"zirve_kirilimi": False, "golden_cross": False}
