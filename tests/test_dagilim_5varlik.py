import numpy as np
import pandas as pd

from src import dagilim_5varlik_testi as d5


def _vg(n=120):
    idx = pd.date_range("2010-01-01", periods=n, freq="W-FRI")
    r = {"hisse": 0.004, "altin": 0.002, "gumus": 0.003, "fon": 0.001, "doviz": 0.0015}
    return pd.DataFrame({k: v for k, v in r.items()}, index=idx)


def test_hedef_toplam_bir():
    h = {"hisse": 0.6, "altin": 0.2, "fon": 0.2}
    for d in (False, True):
        for k in (False, True):
            for g in (False, True):
                assert abs(sum(d5.hedef(h, d, k, g).values()) - 1) < 1e-12
    t = d5.hedef(h, True, True, True)
    assert abs(t["gumus"] - 0.05) < 1e-12 and abs(t["altin"] - 0.075) < 1e-12 and abs(t["doviz_f"] - 0.1) < 1e-12


def test_simule_ve_durum_degisimi():
    vg = _vg()
    idx = vg.index
    hedefler = {idx[0]: {"hisse": 0.6, "altin": 0.2, "fon": 0.2}}
    t = d5.simule(vg, hedefler, idx[0], idx[-1])
    d_s = pd.Series(False, index=idx)
    d_s.iloc[50:] = True
    d = d5.simule(vg, hedefler, idx[0], idx[-1], d_s=d_s)
    assert t.iloc[0] == 1.0 and t.iloc[-1] > 1
    assert d.iloc[-1] > t.iloc[-1]          # döviz fondan hızlı büyüyor
    assert np.isclose(d.iloc[49], t.iloc[49])


def test_k_durumu_histerezis():
    idx = pd.date_range("2010-01-01", periods=80, freq="W-FRI")
    ons = pd.Series(100.0, index=idx)
    ons.iloc[45:55] = np.linspace(110, 150, 10)
    ons.iloc[55:] = 100.0
    k = d5.k_durumu(ons)
    assert k.any() and not k.iloc[-1] and not k.iloc[:45].any()


def test_sinif():
    assert d5.sinif(True, 0.96) == "CANLIYA ADAY"
    assert d5.sinif(True, 0.92).startswith("İZLEMEDE")
    assert d5.sinif(True, 0.5) == "ELENİR" and d5.sinif(False, 0.99) == "ELENİR"


def test_dagilim_izleme_degerler():
    from src import dagilim_izleme as di

    idx = pd.date_range("2026-11-06", periods=20, freq="W-FRI")
    vg = pd.DataFrame({"hisse": 0.01, "altin": 0.0, "gumus": 0.0, "fon": 0.001, "doviz": 0.005}, index=idx)
    reel = pd.Series(-0.02, index=idx)
    d, t = di.degerler(vg, reel, pd.Timestamp("2026-12-13"))
    assert d is not None and t is not None and d > t
    assert di.degerler(vg, reel, pd.Timestamp("2027-06-01")) == (None, None)


def test_altin_varyanti():
    h = {"hisse": 0.4, "altin": 0.2, "fon": 0.4}
    t = d5.hedef(h, True, False, False, d_altin=True)
    assert abs(sum(t.values()) - 1) < 1e-12 and t["doviz_f"] == 0.0 and abs(t["altin_f"] - 0.2) < 1e-12
    vg = _vg()
    vg["altin"] = 0.003                     # altın dövizden hızlı
    idx = vg.index
    hedefler = {idx[0]: {"hisse": 0.6, "altin": 0.2, "fon": 0.2}}
    d_s = pd.Series(False, index=idx)
    d_s.iloc[50:90] = True
    d = d5.simule(vg, hedefler, idx[0], idx[-1], d_s=d_s)
    da = d5.simule(vg, hedefler, idx[0], idx[-1], d_s=d_s, d_altin=True)
    assert np.isclose(d.iloc[49], da.iloc[49]) and da.iloc[-1] > d.iloc[-1]
