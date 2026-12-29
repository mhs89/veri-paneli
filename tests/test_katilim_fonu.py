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


def test_tefas_ilk_istegi_keserse_yeniden_denenir(monkeypatch):
    """29.12.2026 provası: TEFAS ilk isteği yanıtsız kesti, ikincisi geldi; tek deneme 'fon fiyatı yok' diyordu."""
    import borsapy as bp

    import src.katilim_fonu as kf

    sayac = {"n": 0}

    class Sahte:
        def __init__(self, kod):
            pass

        def history(self, start=None):
            sayac["n"] += 1
            if sayac["n"] == 1:
                raise ConnectionError("Server disconnected without sending a response.")
            return pd.DataFrame({"Price": [1.0, 1.1]}, index=pd.to_datetime(["2026-12-25", "2026-12-28"]))

    monkeypatch.setattr(bp, "Fund", Sahte)
    monkeypatch.setattr(kf.time, "sleep", lambda s: None)
    s = kf._gecmis("KTV", "2026-12-01")
    assert sayac["n"] == 2 and s is not None and len(s) == 2


def test_tefas_hep_keserse_uc_denemede_vazgecer(monkeypatch):
    import borsapy as bp

    import src.katilim_fonu as kf

    sayac = {"n": 0}

    class Sahte:
        def __init__(self, kod):
            pass

        def history(self, start=None):
            sayac["n"] += 1
            raise ConnectionError("yok")

    monkeypatch.setattr(bp, "Fund", Sahte)
    monkeypatch.setattr(kf.time, "sleep", lambda s: None)
    assert kf._gecmis("KTV", "2026-12-01") is None and sayac["n"] == kf.DENEME
