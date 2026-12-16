import pandas as pd

from src import yuksek_faiz_testi as yf
from src.birlesik_test import DAGILIM, rejim


def test_hedef_cok_yuksekte_dusuk_hisse():
    t = [pd.Timestamp("2025-01-03"), pd.Timestamp("2025-07-04")]
    reel = pd.Series([0.03, 0.11], index=t)
    cok = reel >= yf.ESIK_Y
    h = yf.hedefler_kur(t, reel, DAGILIM, rejim, cok)
    assert h[t[0]] == DAGILIM["normal"]
    assert h[t[1]] == yf.COK_YUKSEK and abs(sum(h[t[1]].values()) - 1) < 1e-12
    assert yf.hedefler_kur(t, reel, DAGILIM, rejim, None)[t[1]] == DAGILIM["yuksek"]


def test_simule_yalniz_dengelemede_doner():
    idx = pd.date_range("2025-01-03", periods=6, freq="W-FRI")
    vg = pd.DataFrame({"hisse": 0.1, "altin": 0.0, "fon": 0.0}, index=idx)
    s = yf.simule(vg, {idx[0]: {"hisse": 0.5, "altin": 0.25, "fon": 0.25}}, idx[0], idx[-1])
    assert s.iloc[0] == 1.0 and s.iloc[1] > 1.04 and s.is_monotonic_increasing
