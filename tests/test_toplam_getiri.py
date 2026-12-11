"""Temettü dahil getiri katmanı (src/toplam_getiri.py): ağsız, sentetik veriyle."""
import numpy as np
import pandas as pd

from src import toplam_getiri as tg


def _gunler(n=40):
    return pd.bdate_range("2024-01-01", periods=n)


def test_tv_katkisi_temettuyu_oranla_bulur():
    idx = _gunler()
    fiyat = pd.Series(100.0, index=idx)
    ex = idx[20]
    fiyat[idx >= ex] = 95.0                      # 5 TL temettü, ex günü fiyat 5 düşer
    temettulu = fiyat.copy()
    temettulu[idx < ex] = fiyat[idx < ex] * (1 - 5 / 100)   # TradingView usulü geriye düzeltme
    d = tg.tv_katkisi(fiyat, temettulu)
    assert abs(d.sum() - 5 / 95) < 1e-9
    assert (d > 0).sum() == 1                     # yalnız ex gününün haftası


def test_tv_katkisi_bolunme_orana_girmez():
    idx = _gunler()
    fiyat = pd.Series(100.0, index=idx)
    fiyat[idx < idx[10]] = 200.0                  # düzeltilmemiş bölünme iki seride de aynı
    d = tg.tv_katkisi(fiyat, fiyat * 0.97)
    assert d.sum() == 0


def test_kendi_duzeltmemiz_temettuyu_yuttuysa_eklenmez():
    idx = _gunler()
    ham = pd.Series(100.0, index=idx)
    ex = idx[20]
    ham[idx >= ex] = 80.0                         # %20 temettü: kurumsal_islem_duzelt "sermaye işlemi" sanar
    temettulu = ham.copy()
    temettulu[idx < ex] = 80.0
    duz = pd.Series(80.0, index=idx)              # geçmiş düzeltildi, düşüş silindi
    assert tg.tv_katkisi(ham, temettulu, duz).sum() == 0
    assert tg.tv_katkisi(ham, temettulu).sum() > 0.2


def test_isy_katkisi_bedelsize_gore_ham_fiyata_boler():
    idx = pd.date_range("2023-01-06", periods=60, freq="W-FRI")
    duz = pd.Series(50.0, index=idx)              # ham 100; sonradan %100 bedelsiz -> geçmiş 50'ye düzeltildi
    temettu = pd.Series({pd.Timestamp("2023-03-15"): 5.0})   # ham fiyata göre %5
    artirim = pd.DataFrame({"BonusFromCapital": [100.0], "BonusFromDividend": [0.0]},
                           index=[pd.Timestamp("2023-09-01")])
    d = tg.isy_katkisi(temettu, artirim, duz)
    assert abs(d.sum() - 0.05) < 1e-9
    assert tg.bedelsiz_carpani(artirim, pd.Timestamp("2023-10-01")) == 1.0


def test_temizle_asiri_katkiyi_atar():
    k = pd.DataFrame({"A": [0.02, 0.5, 0.0], "B": [0.0, 0.1, np.nan]})
    t, n = tg.temizle(k)
    assert n == 1 and t["A"].iloc[1] == 0 and t["B"].iloc[1] == 0.1 and t["B"].iloc[2] == 0


def test_toplam_getiri_ve_endeks():
    idx = pd.date_range("2024-01-05", periods=4, freq="W-FRI")
    g = pd.DataFrame({"A": [np.nan, 0.0, 0.10, 0.0]}, index=idx)
    k = pd.DataFrame({"A": [0.0, 0.10, 0.0, 0.0]}, index=idx)
    tr = tg.toplam_getiri(g, k)
    assert abs(tr["A"].iloc[1] - 0.10 * tg.NET_ORAN) < 1e-12
    endeks = pd.Series([100.0, 100.0, 110.0, 110.0], index=idx)
    w = pd.DataFrame({"A": 1.0}, index=idx)
    e = tg.endeks_toplam(endeks, k, w)
    assert abs(e.iloc[-1] - 100 * (1 + 0.10 * tg.NET_ORAN) * 1.10) < 1e-9


def test_kaynak_karsilastir():
    idx = pd.date_range("2022-01-07", periods=104, freq="W-FRI")
    a = pd.Series(0.0, index=idx)
    a.iloc[10] = 0.05
    a.iloc[60] = 0.04
    b = a * 1.1
    r = tg.kaynak_karsilastir({"X": a}, {"X": b})
    assert r["hisse_yil"] == 2 and abs(r["oran_ortanca"] - 1.1) < 1e-9 and r["yakin_pay"] == 1.0
