from src import dogrulama as d


def test_tutarli():
    s = {"kod": "A", "fiyat_1": 100, "fiyat_2": 101, "fk_1": 5, "fk_2": 5.2, "hedef_1": 130, "hedef_2": 128}
    assert d.degerlendir(s) == []


def test_sapma_ve_eski_hedef():
    s = {"kod": "A", "fiyat_1": 100, "fiyat_2": 110, "fk_1": 5, "fk_2": 9, "hedef_1": 250, "hedef_2": 140}
    uy = " ".join(d.degerlendir(s))
    assert "fiyat" in uy and "fk" in uy and "hedef" in uy and "tarihini" in uy


def test_eksik_veri_hata_vermez():
    assert d.degerlendir({"kod": "A"}) == []
    assert "tutarlı" in d.rapor([{"kod": "A", "fiyat_1": None, "fiyat_2": None, "fk_1": None, "fk_2": None,
                                  "pddd_1": None, "pddd_2": None, "piyasa_degeri_1": None, "piyasa_degeri_2": None,
                                  "hedef_1": None, "hedef_2": None}])


def test_kurumsal_islem_duzelt():
    import pandas as pd
    from src import veri
    idx = pd.bdate_range("2026-01-01", periods=6)
    c = pd.Series([100, 102, 104, 52, 53, 54], idx, dtype=float)   # 4. gün 1'e 1 bedelsiz (fiyat yarıya)
    df = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1000.0}, index=idx)
    d = veri.kurumsal_islem_duzelt(df)
    assert abs(d["Close"].iloc[2] - 52) < 1e-9 and d["Volume"].iloc[0] == 2000
    assert (d["Close"].pct_change().dropna().abs() < 0.05).all()
    normal = pd.DataFrame({"Open": [100.0, 91], "High": [100.0, 91], "Low": [100.0, 91], "Close": [100.0, 91],
                           "Volume": [1.0, 1]}, index=idx[:2])
    assert veri.kurumsal_islem_duzelt(normal)["Close"].iloc[0] == 100  # %9 düşüş gerçek hareket


def test_kurumsal_islem_kucuk_bedelsiz_ve_veri_boslugu():
    import pandas as pd
    from src import veri
    idx = pd.bdate_range("2026-01-01", periods=4)
    c = pd.Series([100, 100, 80, 81], idx, dtype=float)   # %25 bedelsiz: fiyat x0,80
    df = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=idx)
    d = veri.kurumsal_islem_duzelt(df)
    assert abs(d["Close"].iloc[0] - 80) < 1e-9
    uzun = pd.to_datetime(["2026-01-01", "2026-03-01"])   # 2 aylık işlem durdurma sonrası düşüş gerçek
    g = pd.DataFrame({"Open": [100.0, 70], "High": [100.0, 70], "Low": [100.0, 70], "Close": [100.0, 70],
                      "Volume": [1.0, 1]}, index=uzun)
    assert veri.kurumsal_islem_duzelt(g)["Close"].iloc[0] == 100


def test_2020_oncesi_yuzde_20_gercek_hareket():
    import pandas as pd
    from src import veri
    idx = pd.bdate_range("2019-09-02", periods=3)
    c = pd.Series([100.0, 120.0, 121.0], idx)          # 2019'da ±%20 sınır: tavan günü gerçek hareket
    df = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=idx)
    assert veri.kurumsal_islem_duzelt(df)["Close"].iloc[0] == 100
    c2 = pd.Series([100.0, 50.0, 51.0], idx)           # 1'e 1 bedelsiz 2019'da da yakalanır
    d2 = veri.kurumsal_islem_duzelt(pd.DataFrame({"Open": c2, "High": c2, "Low": c2, "Close": c2, "Volume": 1.0}, index=idx))
    assert abs(d2["Close"].iloc[0] - 50) < 1e-9
