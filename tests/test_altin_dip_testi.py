import numpy as np
import pandas as pd

from src import altin_dip_testi as a

IDX = pd.date_range("2015-01-02", periods=420, freq="W-FRI")


def _veri(ons_getiri, usd_getiri=0.003):
    ons = 1500 * np.exp(np.cumsum(ons_getiri))
    usd = 3 * np.exp(np.cumsum(np.full(len(IDX), usd_getiri)))
    return pd.DataFrame({"gram": ons * usd / a.ONS_GRAM, "usd": usd}, index=IDX)


def test_ons_turetme_gram_ve_kurdan():
    h = a.haftalik(_veri(np.zeros(len(IDX))))
    assert np.allclose(h["ons"], 1500)


def test_bekleme_13_hafta_ikinci_sinyali_engeller():
    k = pd.Series(True, index=IDX[:30])
    s = a.sinyaller(k)
    assert s == [IDX[0], IDX[13], IDX[26]]


def test_derin_dusus_ve_kapi_sinyalleri():
    # 100 hafta düz, 40 hafta sert düşüş, sonra toparlanma; kur sabit
    g = np.r_[np.zeros(100), np.full(40, -0.01), np.full(280, 0.008)]
    h = a.haftalik(_veri(g, 0.0))
    k = a.kosullar(h)
    ilk_derin = k.index[k["K1"]][0]
    assert IDX[100] < ilk_derin < IDX[140]
    assert k["K3"].sum() >= 1 and k.index[k["K3"]][0] > IDX[140]
    assert k["K4"].sum() >= 1   # kur sabitken ons kapısı gram kapısıyla aynı dönemde açılır
    assert k.index[k["K2"]][0] > IDX[140]


def test_rastgele_yuzdelik_ust_uc():
    havuz = np.arange(100, dtype=float)
    assert a.rastgele_yuzdelik(1000.0, havuz, 5, adet=200) == 1.0
    assert a.rastgele_yuzdelik(-1.0, havuz, 5, adet=200) == 0.0


def test_olcum_sonu_sonrasi_giris_sayilmaz_ve_rapor_uretilir():
    g = np.r_[np.zeros(100), np.full(40, -0.01), np.full(280, 0.008)]
    h = a.haftalik(_veri(g))
    tufe = pd.Series(0.01, index=pd.date_range("2014-01-01", "2023-12-01", freq="MS"))
    ozet, tarihler = a.degerlendir(h, tufe, olcum_sonu=IDX[200])
    assert (ozet["Sinyal"] <= 3).all()
    metin = a.rapor(h, tufe, "deneme")
    assert "K4 Ons kapısı" in metin and "yatırım tavsiyesi değildir" in metin
    assert "Dolar/TL" in metin
