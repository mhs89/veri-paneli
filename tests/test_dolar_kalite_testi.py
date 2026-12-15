import pandas as pd

from src import dolar_kalite_testi as dk


def test_sinif_esikleri():
    assert dk.sinif(True, 0.995) == "CANLIYA ADAY"
    assert dk.sinif(True, 0.97) == "İZLEMEDE"
    assert dk.sinif(True, 0.94) == "ELENDİ"
    assert dk.sinif(False, 1.0) == "ELENDİ"


def test_uygun_filtre():
    df = pd.DataFrame({"skor": [3.2, 2.9, 3.5, None], "fk": [5.0, 4.0, -2.0, 3.0]}, index=list("ABCD"))
    assert dk.uygun(df, list("ABCDE")) == ["A"]


def test_secim_ve_agirlik():
    oran = pd.Series({"A": 0.5, "B": 0.2, "C": None})
    assert dk.secim(oran, ["A", "B", "C"]) == ["B", "A"]
    w = dk.agirlikli({pd.Timestamp("2020-01-03"): ["B", "A"]})
    assert sum(w[pd.Timestamp("2020-01-03")].values()) == 0.2
