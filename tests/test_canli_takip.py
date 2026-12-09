from datetime import date

import pandas as pd

from src import canli_takip as ct


def test_dondur_haftada_bir(tmp_path):
    df = pd.DataFrame({"kod": ["A", "B"], "bolum": ["BIST 100"] * 2, "skor": [4.1, 3.9], "kapanis": [10.0, 20.0]})
    assert ct.dondur(df, date(2026, 12, 7), tmp_path) is not None
    assert ct.dondur(df, date(2026, 12, 9), tmp_path) is None          # aynı hafta: değişmez
    assert ct.dondur(df, date(2026, 12, 14), tmp_path) is not None
    assert len(ct.listeler(tmp_path)) == 2


def test_degerlendir_ve_rapor():
    idx = pd.date_range("2025-01-01", "2026-03-01", freq="D")
    fiyat = {"A": pd.Series(10.0, idx), "B": pd.Series(20.0, idx)}
    fiyat["A"].loc["2025-07-01":] = 13.0
    endeks = pd.Series(100.0, idx)
    liste = pd.DataFrame({"kod": ["A", "B"], "kapanis": [10.0, 20.0]})
    s = ct.degerlendir(liste, date(2025, 1, 2), fiyat, endeks, lambda a, b: 0.1, date(2026, 3, 1))
    assert abs(s["6 ay"]["getiri"] - 0.15) < 1e-9 and s["12 ay"]["tufe"] == 0.1
    yeni = ct.degerlendir(liste, date(2026, 2, 1), fiyat, endeks, lambda a, b: 0.01, date(2026, 3, 1))
    assert yeni["6 ay"] is None
    m = ct.rapor([s, yeni], date(2026, 3, 1))
    assert "bekleniyor" in m and "enflasyonu yendi" in m
