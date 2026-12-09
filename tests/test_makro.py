import pandas as pd

from src import makro


def _s(degerler):
    return pd.Series(degerler, index=pd.date_range("2026-12-01", periods=len(degerler)))


def test_dolar_sert_yukselis_alarm():
    g = {"ad": "Dolar/TL", "gunluk_esik": 0.02, "haftalik_esik": 0.04, "yon": "yukari"}
    assert makro.degisim_kontrol(_s([40, 40, 40, 40, 40, 40, 41]), g)["alarm"]  # +2.5%
    assert not makro.degisim_kontrol(_s([40, 40, 40, 40, 40, 40, 40.2]), g)["alarm"]


def test_endeks_yalniz_dususte_alarm():
    g = {"ad": "BIST 100", "gunluk_esik": 0.04, "haftalik_esik": 0.08, "yon": "asagi"}
    assert makro.degisim_kontrol(_s([100] * 6 + [95]), g)["alarm"]
    assert not makro.degisim_kontrol(_s([100] * 6 + [105]), g)["alarm"]


def test_vix_seviye():
    g = {"ad": "VIX", "seviye_esik": 30}
    assert makro.degisim_kontrol(_s([20, 31]), g)["alarm"]
    assert not makro.degisim_kontrol(_s([20, 25]), g)["alarm"]


def test_ayarlar_okunur():
    a = makro.ayarlari_oku()
    assert {g["ad"] for g in a["gostergeler"]} >= {"Dolar/TL", "BIST 100"}
    assert "tcmb_faiz_indirimi" in a["sektor_etkileri"]


def test_donem_degisimleri_ve_takvim():
    import pandas as pd
    from src import makro
    idx = pd.date_range("2025-01-01", "2026-12-07", freq="D")
    k = pd.Series(range(1, len(idx) + 1), idx, dtype=float)
    d = makro.donem_degisimleri(k)
    assert set(d) == {"1 ay", "3 ay", "6 ay", "1 yıl"}
    assert abs(d["1 ay"] - (k.iloc[-1] / k.iloc[-31] - 1)) < 1e-12
    vix = makro.degisim_kontrol(k / 20, {"ad": "VIX", "seviye_esik": 1000})
    assert vix["1 yıl"] is not None and vix["gunluk"] is not None
    t = makro.takvim_turkce(pd.DataFrame({"Date": [pd.Timestamp("2026-12-09")], "Time": ["17:00:00"],
                                          "Country": ["US"], "Event": ["CPI"], "Forecast": [None]}))
    assert list(t.columns) == ["Tarih", "Saat", "Ülke", "Olay", "Beklenti"]
    assert t.iloc[0]["Tarih"] == "09.12.2026" and t.iloc[0]["Ülke"] == "ABD" and t.iloc[0]["Saat"] == "17:00"
