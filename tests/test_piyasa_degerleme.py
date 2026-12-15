import pandas as pd

from src import piyasa_degerleme as pdeg


def test_toplam_zarar_dahil_ve_eksi_ozkaynak_haric():
    t = pdeg.toplam([(100.0, 10.0, 50.0), (100.0, -5.0, -10.0), (None, 3.0, 5.0)])
    assert abs(t["fk"] - 200 / 5) < 1e-9          # zarar edenin kârı toplamı düşürür
    assert abs(t["pddd"] - 100 / 50) < 1e-9       # eksi özkaynak dışarıda
    assert t["n"] == 2
    assert pdeg.toplam([(100.0, -5.0, 10.0)])["fk"] is None


def test_yuzdelik_ve_ifade():
    s = pd.Series(range(1, 11), dtype=float)
    assert pdeg.yuzdelik(s, 1.5) == 0.1
    assert pdeg.ifade(0.1) == "geçmişine göre ucuz"
    assert pdeg.ifade(0.5) == "geçmişinin olağan aralığında"
    assert pdeg.ifade(0.9) == "geçmişine göre pahalı"
    assert pdeg.ifade(None) == "kıyas yok"


def test_satir_ve_ozet():
    idx = pd.date_range("2016-01-31", periods=130, freq="ME")
    seri = pd.DataFrame({"fk": [8.0 + (i % 10) for i in range(130)],
                         "pddd": [1.0 + (i % 10) / 10 for i in range(130)], "n": 90}, index=idx)
    o = pdeg.ozetle(seri, {"tarih": "2026-12-15", "fk": 7.5, "pddd": 1.05, "n": 95})
    m = pdeg.satir(o)
    assert m.startswith("Piyasa değerlemesi") and "geçmişine göre ucuz" in m and "F/K 7,5" in m
    assert "Yatırım tavsiyesi değildir." in pdeg.ozet_metni(o, "test")
    assert pdeg.satir(None) is None
