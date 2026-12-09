import numpy as np
import pandas as pd

from src import fikir_testi as ft


def test_dengeleme_tarihleri_ocak_temmuz():
    idx = pd.date_range("2019-12-06", "2021-01-29", freq="W-FRI")
    t = ft.dengeleme_tarihleri(idx, pd.Timestamp("2020-01-01"))
    assert [d.strftime("%Y-%m") for d in t] == ["2020-01", "2020-07", "2021-01"]


def test_deger_ve_dusuk_oynaklik():
    idx = pd.date_range("2020-01-03", periods=60, freq="W-FRI")
    rng = np.random.default_rng(0)
    k = pd.DataFrame({"SAKIN": 100 * np.exp(np.cumsum(rng.normal(0.01, 0.005, 60))),
                      "OYNAK": 100 * np.exp(np.cumsum(rng.normal(0.0, 0.10, 60)))}, index=idx)
    h = pd.DataFrame(1000.0, index=idx, columns=k.columns)
    assert ft.sec_dusuk_oynaklik(k, h, idx[40], n=1) == ["SAKIN"]
    w = ft.agirlik_tablosu(idx, {idx[0]: ["SAKIN"]}, k.columns)
    v = ft.deger(w, k.pct_change())
    assert v.iloc[-1] > 1.3


def test_reel_faiz_agirligi():
    idx = pd.date_range("2020-01-03", periods=40, freq="W-FRI")
    faiz = pd.Series([10.0] * 20 + [50.0] * 20, index=idx)
    tufe = pd.Series(0.20, index=idx)
    w = ft.reel_faiz_agirligi(idx, faiz, tufe)
    assert w["hisse"].iloc[10] == 1.0          # reel faiz eksi
    assert w["hisse"].iloc[25] == 0.3          # reel faiz artı ve yükselmiş
    assert w["hisse"].iloc[-1] == 0.6          # artı ama 3 aydır sabit


def test_yillik_dengeleme_ve_gecti():
    idx = pd.date_range("2020-01-03", periods=104, freq="W-FRI")
    g = pd.DataFrame({"hisse": 0.01, "altin": 0.0, "fon": 0.0}, index=idx)
    v = ft.deger_yillik_dengeleme(g, {"hisse": 0.6, "altin": 0.2, "fon": 0.2})
    assert 1.5 < v.iloc[-1] < 2.0
    r = {"Yıllık getiri": 0.5, "BIST 100 yıllık": 0.4, "6 ayda enflasyonu %5+ yendiği dönem": 0.7,
         "12 ayda enflasyonu %10+ yendiği yıl": 0.6, "Rastgele portföylere göre yüzdelik": None}
    assert ft.gecti_mi(r, {"Yıllık getiri": 0.1, "BIST 100 yıllık": 0.0}) == "GEÇTİ"
    assert ft.gecti_mi(r, {"Yıllık getiri": -0.1, "BIST 100 yıllık": 0.0}).startswith("2020-2025")
