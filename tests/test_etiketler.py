import numpy as np
import pandas as pd

from src import etiketler as et


def _seri(adimlar):
    """adimlar: [(gün sayısı, günlük getiri)] -> kapanış serisi."""
    r = np.concatenate([np.full(n, g) for n, g in adimlar])
    idx = pd.bdate_range("2019-01-01", periods=len(r))
    return pd.Series(100 * np.cumprod(1 + r), index=idx)


def test_dinlenmis_buyuk():
    endeks = _seri([(1300, 0.0)])
    k = _seri([(292, 0.0), (504, 0.002), (504, -0.0002)])  # 4-2 yıl önce koştu, son 2 yıl geride
    o = et.fiyat_olcumleri(k, endeks)
    assert o["gg_once"] > 0.4 and o["gg24"] < 0
    assert et.etiketle(o, 5) == ["Dinlenmiş büyük"]
    assert et.etiketle(o, 60) == []          # orta ölçek: etiket yok
    assert et.etiketle(o, None) == []


def test_kaymagi_yenmis():
    endeks = _seri([(1300, 0.0)])
    k = _seri([(544, 0.0), (756, 0.001)])   # son 3 yıl sürekli yükseliş, hâlâ sürüyor
    o = et.fiyat_olcumleri(k, endeks)
    assert o["gg36"] >= 0.4 and o["gg12"] > 0
    assert et.etiketle(o, 10) == ["Kaymağı yenmiş"]
    assert "Son 3 yılda" in et.aciklama("Kaymağı yenmiş", {**o, "marj_zirve": True})


def test_spekulatif_kucuk():
    rng = np.random.default_rng(1)
    endeks = _seri([(400, 0.0)])
    k = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.07, 400)), index=endeks.index)
    o = et.fiyat_olcumleri(k, endeks)
    assert et.etiketle(o, 250) == ["Spekülatif / sert hareketli"]
    assert et.etiketle(o, 20) != ["Spekülatif / sert hareketli"]
    assert et.aciklama("Spekülatif / sert hareketli", o)


def test_bilanco_surprizi():
    # Birikimli net kâr: 2023 her çeyrek 10, 2024 her çeyrek 10, 2025Q1 30
    v = {"net": {"2023Q1": 10, "2023Q2": 20, "2023Q3": 30, "2023Q4": 40,
                 "2024Q1": 10, "2024Q2": 20, "2024Q3": 30, "2024Q4": 40, "2025Q1": 30}}
    s, a = et.bilanco_surprizi(v, 2025, 1)
    assert s is True and "3.0 katı" in a
    v["net"]["2025Q1"] = 12
    assert et.bilanco_surprizi(v, 2025, 1)[0] is False
    assert et.bilanco_surprizi({}, 2025, 1)[0] is None
    # geçen yıl zarar, bu yıl kâr ve trendin üstünde
    v["net"].update({"2024Q1": -5, "2025Q1": 25})
    assert et.bilanco_surprizi(v, 2025, 1)[0] is True


def test_temel_etiketler_ve_sira():
    assert et.etiketle_temel(True, None) == ["Değer tuzağı"]
    assert et.etiketle_temel(None, True) == ["Bilanço sürprizi"]
    assert et.etiketle_temel(False, False) == []
    s = et.piyasa_degeri_sirasi(pd.DataFrame({"piyasa_degeri_mn_tl": [5, 50, 10]}, index=["A", "B", "C"]))
    assert s == {"B": 1, "C": 2, "A": 3}
    assert et.piyasa_degeri_sirasi(None) == {}

