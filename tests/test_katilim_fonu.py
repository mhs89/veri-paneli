import pandas as pd

from src import katilim_fonu as kf


def test_en_uzun_gecmisli_fon_secilir():
    veri = {"PPG": pd.Series(1.0, pd.date_range("2021-01-01", periods=100)),
            "PPK": pd.Series(1.0, pd.date_range("2020-01-05", periods=100)),
            "TLK": None}
    kod, s = kf.seri("otomatik", "2020-01-01", getir=lambda k, b: veri.get(k))
    assert kod == "PPK" and s.index[0] == pd.Timestamp("2020-01-05")
    assert kf.kodlar("ppk") == ["PPK"] and kf.kodlar(None) == kf.ADAYLAR
    assert kf.seri("XYZ", "2020-01-01", getir=lambda k, b: None) == (None, None)
