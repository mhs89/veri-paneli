import pandas as pd

from src import erken_boga as eb


def _akis():
    ay = pd.date_range("2019-01-31", periods=12, freq="ME")
    return pd.Series([-5, -5, -5, -1, -1, 3, 4, 4, 4, 4, 4, 4], index=ay, dtype=float)


def test_akis_dondu_gecikmeli():
    a = _akis()
    # 10 Ağustos: Haziran verisi henüz yayımlanmadı (ay sonu + 45 gün); son bilinen Mart-Mayıs toplamı negatif
    assert not eb.akis_dondu(a, pd.Timestamp("2019-08-10"))
    assert eb.akis_dondu(a, pd.Timestamp("2019-10-20"))
    # bir çeyrek sonra önceki 3 ay da pozitif: dönüş değil
    assert not eb.akis_dondu(a, pd.Timestamp("2020-01-20"))


def test_iki_kosul_yeter():
    idx = pd.date_range("2019-01-04", periods=60, freq="W-FRI")
    reel = pd.Series(range(60, 0, -1), index=idx, dtype=float)   # hep düşüyor: (a) doğru
    fk = pd.Series(dtype=float, index=pd.DatetimeIndex([]))                                   # (c) hiç doğru değil
    karar = [idx[45], idx[58]]
    kad, acilma, sinyal, say = eb.b2_kademesi(idx, reel, fk, _akis(), karar)
    assert say["a"] == 2 and say["c"] == 0
    assert bool(sinyal[idx[45]]) == eb.akis_dondu(_akis(), idx[45])


def test_siniflandir():
    assert eb.siniflandir([True] * 3, 0.96, 8) == "CANLIYA ADAY"
    assert eb.siniflandir([True] * 3, 0.96, 3).startswith("İZLEMEDE")
    assert eb.siniflandir([True] * 3, 0.92, 8) == "İZLEMEDE"
    assert eb.siniflandir([True, False, True], 0.99, 8) == "ELENDİ"
    assert eb.siniflandir([True] * 3, 0.85, 8) == "ELENDİ"
