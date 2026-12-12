from datetime import date

import numpy as np
import pandas as pd

from src import ileri_kayit as ik


def _veri():
    idx = pd.date_range("2026-12-04", periods=60, freq="W-FRI")
    kap = pd.DataFrame({k: np.linspace(10, 10 * (1 + i / 10), 60) for i, k in enumerate("ABCDEFGHIJKL")}, index=idx)
    endeks = pd.Series(np.linspace(100, 120, 60), index=idx)
    tufe = pd.Series(np.linspace(1, 1.3, 60), index=idx)
    return kap, endeks, tufe


def test_ay_kayitli_ve_hafta():
    kap, _, _ = _veri()
    assert ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2026, 12, 31))
    assert not ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2027, 1, 2))
    assert ik.hafta(kap.index, date(2026, 12, 10)) == pd.Timestamp("2026-12-04")
    assert ik.hafta(kap.index, date(2026, 1, 1)) is None


def test_degerlendir_ve_rapor():
    kap, endeks, tufe = _veri()
    kayit = {"tarih": "2026-12-10", "hafta": "2026-12-04", "evren": list(kap.columns),
             "listeler": {ik.LISTELER[0]: ["L", "K"], ik.LISTELER[1]: ["A"], ik.LISTELER[2]: []}}
    s = ik.degerlendir(kayit, kap, endeks, tufe, np.random.default_rng(0))
    assert len(s) == 3
    b = s[0]["bugüne kadar"]
    assert b["getiri"] > b["bist"] and b["yuzdelik"] > 0.8      # en çok yükselen iki hisse
    assert s[0]["6 ay"]["getiri"] is not None and s[0]["12 ay"]["getiri"] is not None
    assert s[2]["bugüne kadar"]["getiri"] is None               # boş liste
    metin, ozet = ik.rapor(s)
    assert ozet[-1] == "Yatırım tavsiyesi değildir." and len(ozet) <= 10 and "| 2026-12-10 |" in metin
