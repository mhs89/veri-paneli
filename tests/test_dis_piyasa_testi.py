import pandas as pd

from src import dis_piyasa_testi as dp
from src import dogruluk as dg


def test_on_kayit_var():
    assert dg.kayitli_mi(dp.TEST_ADI)


def test_dusus_donemleri_tek_donem():
    t = pd.date_range("2008-01-04", periods=6, freq="W-FRI")
    s = pd.Series([100, 90, 84, 80, 89, 95], index=t)
    d = dp.dusus_donemleri(s)
    assert len(d) == 1 and d[0]["zirve"] == t[0] and d[0]["dip"] == t[3] and d[0]["sinyal"] == t[4]


def test_temizle_ve_sinif():
    r, n = dp.temizle(pd.DataFrame({"a": [0.1, 2.0, -0.9]}))
    assert n == 2 and list(r["a"]) == [0.1, 0.0, 0.0]
    assert dp.sinif_y(0.96, True, 8) == "CANLIYA ADAY" and dp.sinif_y(0.92, True, 9) == "İZLEMEDE"
    assert dp.sinif_y(0.5, True, 9) == "ELENDİ"


def test_genel_okuma():
    s = [{"ad": "Arjantin", "sinif": "İZLEMEDE"}, {"ad": "Brezilya", "sinif": "ELENDİ"},
         {"ad": "Polonya", "sinif": "ELENDİ"}, {"ad": "Güney Afrika", "sinif": "DEĞERLENDİRİLEMEDİ"}]
    assert "yüksek enflasyon" in dp.genel_okuma(s)
