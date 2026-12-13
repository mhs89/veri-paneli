import pandas as pd

from src import dayaniklilik_testi as dt


def test_dusus_donemleri_yalniz_o_gun_bilinenle():
    idx = pd.date_range("2010-01-01", periods=12, freq="W-FRI")
    s = pd.Series([100, 110, 100, 90, 80, 85, 89, 95, 100, 120, 95, 90], index=idx, dtype=float)
    d = dt.dusus_donemleri(s)
    assert len(d) == 1
    assert d[0]["zirve"] == idx[1] and d[0]["dip"] == idx[4]
    assert d[0]["sinyal"] == idx[6]          # 89 >= 1,10 x 80 = 88; 85 değil
    assert round(d[0]["derinlik"], 4) == round(80 / 110 - 1, 4)
    # sinyalden sonra zirve yeniden: 120 zirve, 95 ve 90 düşüş ama toparlanma yok
    assert dt.dusus_donemleri(s.iloc[:6]) == []


def test_istikrar_puani_bos_veri_notr():
    assert dt.istikrar_puani({}, (2020, 4)) == 3.0


def test_sirali_sepet_ve_siniflar():
    sep = dt.sirali_sepet(["A", "B", "C", "D"], ["A", "C"], (1, 1))
    assert sep == {"A": 0.5, "B": 0.5}
    assert dt.sinif_y(0.96, True, 9) == "CANLIYA ADAY"
    assert dt.sinif_y(0.96, True, 5) == "İZLEMEDE"
    assert dt.sinif_y(0.89, True, 9) == "ELENDİ"
    assert dt.sinif_b(0.97, False, True) == "ELENDİ"
    assert dt.sinif_b(0.93, True, True) == "İZLEMEDE"
