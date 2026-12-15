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


def test_tahvil_csv_ve_fark_serisi():
    metin = "observation_date,IRLTLT01TRM156N\n2020-01-01,11.5\n2020-02-01,.\n2020-03-01,12.0\n"
    t = pdeg.tahvil_csv_ayristir(metin)
    assert list(t.values) == [11.5, 12.0] and t.index[0] == pd.Timestamp("2020-01-31")
    fk = pd.Series([10.0, 8.0, -3.0], index=pd.to_datetime(["2020-01-31", "2020-03-31", "2020-04-30"]))
    bek = pd.Series([9.0, 10.0], index=pd.to_datetime(["2020-01-31", "2020-03-31"]))
    df = pdeg.fark_serisi(fk, t, bek)
    assert len(df) == 2                                    # eksi F/K dışarıda
    assert abs(df["fark"].iloc[0] - (10 - 11.5)) < 1e-9    # kâr verimi %10 - tahvil %11,5
    assert abs(df["reel_fark"].iloc[1] - (12.5 - (12.0 - 10.0))) < 1e-9


def test_ifade_fark_yonu():
    assert pdeg.ifade_fark(0.9) == "tahvile göre hisseler geçmişine göre ucuz"
    assert pdeg.ifade_fark(0.1) == "tahvile göre hisseler geçmişine göre pahalı"
    assert pdeg.ifade_fark(0.5) == "tahvile göre olağan aralıkta"
    assert pdeg.ifade_fark(None) == "kıyas yok"


def test_tahvil_gecmisi_indirme_olmazsa_dosya(tmp_path):
    d = tmp_path / "t.csv"
    s, k = pdeg.tahvil_gecmisi(indir=lambda: "observation_date,x\n2021-05-01,18.0\n", dosya=d)
    assert float(s.iloc[0]) == 18.0 and d.exists()

    def hata():
        raise OSError("yok")
    s2, k2 = pdeg.tahvil_gecmisi(indir=hata, dosya=d)
    assert float(s2.iloc[0]) == 18.0 and "kayıtlı" in k2
    s3, _ = pdeg.tahvil_gecmisi(indir=hata, dosya=tmp_path / "yok.csv")
    assert s3 is None


def test_kar_verimi_ozet_ve_satir():
    idx = pd.date_range("2016-01-31", periods=130, freq="ME")
    seri = pd.DataFrame({"fk": [10.0] * 130, "pddd": 1.5, "n": 90}, index=idx)   # kâr verimi %10
    tahvil = pd.Series([10.0 + (i % 10) for i in range(130)], index=idx)            # fark 0 .. -9
    bek = pd.Series([8.0] * 130, index=idx)
    kv = pdeg.kar_verimi_ozetle(seri, 8.0, tahvil, 37.5, bek, "test")
    assert abs(kv["fark"] - (12.5 - 37.5)) < 1e-9
    assert kv["fark_kiyas"]["yuzdelik_10y"] == 0.0
    assert kv["fark_kiyas"]["ifade"] == "tahvile göre hisseler geçmişine göre pahalı"
    assert abs(kv["reel_fark"] - (12.5 - 29.5)) < 1e-9
    assert pdeg.kar_verimi_ozetle(seri, 8.0, tahvil, None, bek) is None   # bugünkü tahvil yoksa satır yok
    o = pdeg.ozetle(seri, {"tarih": "2026-12-15", "fk": 8.0, "pddd": 1.0, "n": 95})
    assert pdeg.kar_verimi_satiri(o) is None                               # eski JSON'la çalışır
    o["kar_verimi"] = kv
    m = pdeg.kar_verimi_satiri(o)
    assert m.startswith("Kâr verimi ve tahvil") and "%12,5" in m and "-25,0 puan" in m
    assert "tek başına ucuzluk demek değildir" in m
    assert "Kâr verimi %12,5" in pdeg.ozet_metni(o, "test")
    kisa = pdeg.kar_verimi_ozetle(seri.iloc[-20:], 8.0, tahvil.iloc[-20:], 37.5, None)
    assert kisa["fark_kiyas"]["ifade"] == "kıyas yok" and kisa["reel_fark"] is None
    assert "geçmiş kıyası yok" in pdeg.kar_verimi_satiri({"kar_verimi": kisa})
