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


def test_fark_serisi_ve_faiz_dosyasi(tmp_path):
    d = tmp_path / "faiz.csv"
    pd.DataFrame({"politika": [11.0, 11.5, 12.0]},
                 index=pd.to_datetime(["2020-01-10", "2020-01-31", "2020-03-27"])).to_csv(d)
    f = pdeg.politika_aylik(d)
    assert list(f.values) == [11.5, 12.0] and f.index[0] == pd.Timestamp("2020-01-31")   # ay sonu son değer
    assert pdeg.politika_aylik(tmp_path / "yok.csv") is None
    fk = pd.Series([10.0, 8.0, -3.0], index=pd.to_datetime(["2020-01-31", "2020-03-31", "2020-04-30"]))
    bek = pd.Series([9.0, 10.0], index=pd.to_datetime(["2020-01-31", "2020-03-31"]))
    df = pdeg.fark_serisi(fk, f, bek)
    assert len(df) == 2                                    # eksi F/K dışarıda
    assert abs(df["fark"].iloc[0] - (10 - 11.5)) < 1e-9    # kâr verimi %10 - faiz %11,5
    assert abs(df["reel_fark"].iloc[1] - (12.5 - (12.0 - 10.0))) < 1e-9


def test_ifade_fark_yonu():
    assert pdeg.ifade_fark(0.9) == "faize göre hisseler geçmişine göre ucuz"
    assert pdeg.ifade_fark(0.1) != pdeg.ifade_fark(0.9)
    assert pdeg.ifade_fark(None) == "kıyas yok"


def test_kar_verimi_ozet_ve_satir():
    idx = pd.date_range("2016-01-31", periods=130, freq="ME")
    seri = pd.DataFrame({"fk": [10.0] * 130, "pddd": 1.5, "n": 90}, index=idx)   # kâr verimi %10
    faiz = pd.Series([10.0 + (i % 10) for i in range(129)] + [37.5], index=idx)    # fark 0 .. -9, bugün -25
    bek = pd.Series([8.0] * 130, index=idx)
    kv = pdeg.kar_verimi_ozetle(seri, 8.0, faiz, bek, 37.4, "test")
    assert abs(kv["fark"] - (12.5 - 37.5)) < 1e-9 and abs(kv["fark_10y"] - (12.5 - 37.4)) < 1e-9
    assert kv["fark_kiyas"]["yuzdelik_10y"] < 0.02
    assert "pahalı" in kv["fark_kiyas"]["ifade"]
    assert abs(kv["reel_fark"] - (12.5 - 29.5)) < 1e-9
    assert pdeg.kar_verimi_ozetle(seri, 8.0, None, bek) is None          # faiz yoksa satır yok
    o = pdeg.ozetle(seri, {"tarih": "2026-12-15", "fk": 8.0, "pddd": 1.0, "n": 95})
    assert pdeg.kar_verimi_satiri(o) is None                               # eski JSON'la çalışır
    o["kar_verimi"] = kv
    m = pdeg.kar_verimi_satiri(o)
    assert m.startswith("Kâr verimi ve faiz") and "%12,5" in m and "-25,0 puan" in m and "%37,4" in m
    assert "tek başına ucuzluk demek değildir" in m
    assert "Kâr verimi %12,5" in pdeg.ozet_metni(o, "test")
    kisa = pdeg.kar_verimi_ozetle(seri.iloc[-20:], 8.0, faiz.iloc[-20:], None)
    assert kisa["fark_kiyas"]["ifade"] == "kıyas yok" and kisa["reel_fark"] is None
    assert "geçmiş kıyası yok" in pdeg.kar_verimi_satiri({"kar_verimi": kisa})


def test_evds_tufe_yedegi(tmp_path):
    from src import tms29
    d = tmp_path / "makro.csv"
    idx = pd.date_range("2024-01-31", periods=12, freq="ME")
    pd.DataFrame({"tufe": [100 * 1.03 ** i for i in range(12)]}, index=idx).to_csv(d)
    try:
        assert pdeg.evds_tufe_yukle(d)
        oran = tms29.carpan((2024, 4), (2024, 3))
        assert abs(oran - 1.03 ** 3) < 1e-9          # Eylül -> Aralık üç ay %3
    finally:
        tms29.ayarla(None, "")
    assert not pdeg.evds_tufe_yukle(tmp_path / "yok.csv")


def test_kisa_baslik():
    o = {"bugun": {"fk": 8.8, "pddd": 0.99},
         "kiyas": {"fk": {"ifade": "geçmişinin olağan aralığında"}, "pddd": {"ifade": "geçmişine göre ucuz"}}}
    assert pdeg.kisa_baslik(o) == "Piyasa değerlemesi: F/K 8,8 olağan · PD/DD 0,99 ucuz"
    o["bugun"]["fk"] = None
    o["kiyas"]["pddd"]["ifade"] = "kıyas yok"
    assert pdeg.kisa_baslik(o) == "Piyasa değerlemesi: PD/DD 0,99"
    assert pdeg.kisa_baslik(None) is None and pdeg.kisa_baslik({"bugun": {}}) is None
