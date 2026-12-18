from datetime import date

import numpy as np
import pandas as pd

from src import ileri_olcum as io

IDX = pd.date_range("2027-01-01", periods=10, freq="W-FRI")


def _kayit(tarih, hafta, kodlar):
    return {"tarih": tarih, "hafta": str(IDX[hafta].date()), "listeler": {"Sepet": kodlar}}


def _fiyat():
    return pd.DataFrame({"A": np.linspace(10, 19, 10), "B": [10.0] * 10, "C": [20.0] * 10}, index=IDX)


def test_zincir_ve_maliyet():
    k = _fiyat()
    ks = [_kayit("2027-01-04", 0, ["A", "B"]), _kayit("2027-02-04", 5, ["B", "C"])]
    v = io.portfoy(ks, "Sepet", k, maliyet=False, toplam=False)
    # ilk dönem: A 10->15 (+%50), B sabit => +%25; ikinci dönem B, C sabit
    assert abs(v.iloc[5] - 1.25) < 1e-12 and abs(v.iloc[-1] - 1.25) < 1e-12
    m = io.portfoy(ks, "Sepet", k, toplam=False)
    beklenen = (1 - 0.002) * 1.25 * (1 - 0.004 * 0.5)
    assert abs(m.iloc[-1] - beklenen) < 1e-12


def test_temettu_eklenir():
    k = _fiyat()
    kat = pd.DataFrame(0.0, index=IDX, columns=["B"])
    kat.iloc[3, 0] = 0.10
    ks = [_kayit("2027-01-04", 0, ["B"])]
    v = io.portfoy(ks, "Sepet", k, kat, maliyet=False)
    assert abs(v.iloc[-1] - (1 + 0.10 * io.NET_ORAN)) < 1e-12


def test_kesilen_hisse_son_fiyatta_ve_duyarlilik():
    k = _fiyat()
    k.loc[IDX[4]:, "A"] = np.nan          # 4. haftadan sonra fiyat yok
    ks = [_kayit("2027-01-04", 0, ["A"])]
    tut = io.portfoy(ks, "Sepet", k, maliyet=False, toplam=False)
    assert abs(tut.iloc[-1] - 1.3) < 1e-12
    kes = io.portfoy(ks, "Sepet", k, maliyet=False, toplam=False, ayrilis=-0.30)
    assert abs(kes.iloc[-1] - 1.3 * 0.7) < 1e-12


def test_olcumler_ve_xirr():
    v = pd.Series([1.0, 1.2, 0.9, 1.1], index=IDX[:4])
    assert abs(io.maks_dusus(v) - (0.9 / 1.2 - 1)) < 1e-12
    r = io.xirr([(pd.Timestamp("2027-01-01"), -1.0), (pd.Timestamp("2028-01-01"), 1.1)])
    assert abs(r - 0.1) < 1e-3
    assert io.xirr([(pd.Timestamp("2027-01-01"), 1.0)]) is None


def test_degisimler_ve_ozet():
    ks = [_kayit("2027-01-04", 0, ["A", "B"]), _kayit("2027-02-04", 5, ["B", "C"])]
    d = io.degisimler(ks, "Sepet")
    assert d[1]["giren"] == ["C"] and d[1]["cikan"] == ["A"]
    tufe = pd.Series(np.linspace(100, 103, 10), index=IDX)
    endeks = pd.Series(np.linspace(100, 110, 10), index=IDX)
    s = io.olc(ks, "Sepet", _fiyat(), None, endeks, None, tufe)
    assert s["hafta"] == 9 and s["bist30"] is None and abs(s["bist100"] - 0.10) < 1e-12
    assert abs(s["reel_fisher"] - ((1 + s["twr"]) / 1.03 - 1)) < 1e-12
    satir = io.ozet([s], date(2027, 3, 4))
    assert satir[-1] == "Yatırım tavsiyesi değildir." and len(satir) <= 10
