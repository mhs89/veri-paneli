"""Anlaşma sonrası fiyat ölçümünün kuralları (ön kayıt: anlasma_fiyat), kurgu veriyle."""
import numpy as np
import pandas as pd

from src import anlasma_fiyat_testi as t

TAK = pd.bdate_range("2026-01-05", periods=200)


def _f(duz, sermaye=1e6):
    return pd.DataFrame({"duz": duz, "ham": duz, "tepe": np.array(duz) + 1.0, "sermaye": sermaye, "pd": 0.0}, index=TAK)


def _b(no, zaman, tutar=1e7, kod="AAA"):
    return {"no": str(no), "zaman": zaman, "kodlar": [kod], "tutar": tutar, "para": "TL", "tutar_tl": tutar, "tur": "Sözleşme", "baglam": ""}


def test_alim_gunu():
    assert t.gun_sirasi(TAK, pd.Timestamp("2026-01-07 09:00")) == (1, 2)      # sabah: o günün kapanışı
    assert t.gun_sirasi(TAK, pd.Timestamp("2026-01-07 14:00")) == (1, 3)      # öğleden sonra: ertesi gün
    assert t.gun_sirasi(TAK, pd.Timestamp("2026-01-07 19:00")) == (2, 3)      # seans sonrası
    assert t.gun_sirasi(TAK, pd.Timestamp("2026-01-10 11:00")) == (4, 5)      # cumartesi -> pazartesi


def test_suzgec():
    f = {"AAA": _f([100.0] * 200)}                                           # piyasa değeri 100 mn; %5 = 5 mn
    aday = [_b(1, "2026-01-07T09:00:00"), _b(2, "2026-01-20T09:00:00", 2e7), _b(3, "2026-05-20T09:00:00"),
            _b(4, "2026-06-01T09:00:00", 3e7), _b(5, "2026-06-02T09:00:00", 4e6), _b(6, "2026-06-02T09:00:00", kod="YOK")]
    o, say = t.olay_sec(aday, f, TAK)
    assert [x["no"] for x in o] == ["1", "4"]
    assert say == {"buyuk": 4, "63_gun_icinde": 1, "ayni_tutar_tekrari": 1, "kucuk": 1, "fiyat_yok": 1}
    assert abs(o[0]["oran"] - 0.10) < 1e-9


def test_tavanda_alinamaz():
    d = [100.0, 100.0, 110.0, 121.0] + [122.0] * 196
    f = _f(d)
    f.iloc[2, f.columns.get_loc("tepe")] = 110.0
    f.iloc[3, f.columns.get_loc("tepe")] = 121.0
    o, _ = t.olay_sec([_b(1, "2026-01-07T09:00:00", 2e7)], {"AAA": f}, TAK)
    assert o[0]["giris"] == 4 and o[0]["kayma"] == 2


def test_kaynak_secimi():
    a, b = np.array([100.0, 101, 102]), np.array([100.0, 50, 51])
    g = TAK[:3]
    assert t.pencere_getirisi(a, a, g)[1] == "uyumlu"
    v, k = t.pencere_getirisi(a, b, g)
    assert k == "isy_secildi" and abs(v - 0.02) < 1e-9
    assert t.pencere_getirisi(b, a, g)[1] == "yahoo_secildi"
    assert t.pencere_getirisi(b, None, g)[0] is None
    assert t.pencere_getirisi(a, np.array([100.0, 105, 110]), g) == (None, "kaynaklar_ayri")


def test_hesap_ve_pencere():
    en = pd.DataFrame({"fiyat": 1.0, "getiri": np.linspace(100, 299, 200)}, index=TAK)
    duz = np.full(200, 100.0); duz[31:] = 110.0
    yah = pd.DataFrame({"AAA": duz, "BBB": 50.0}, index=TAK)
    o = {"kod": "AAA", "zaman": "2026-02-10T09:00:00", "once": 25, "giris": 26, "oran": 0.1, "kar": "karli", "sermaye_uyum": True, "neden": None}
    d, k = t.hesap([o, dict(o, giris=150, once=149), dict(o, sermaye_uyum=False)], {"AAA": _f(duz)}, yah, en, {})
    r = d.iloc[0]
    assert abs(r["f21"] - (0.10 - (147 / 126 - 1))) < 1e-9 and abs(r["f63"] - (0.10 - (189 / 126 - 1))) < 1e-9
    assert pd.isna(d.iloc[1]["f63"]) and pd.notna(d.iloc[1]["f21"])           # 3 aylık pencere dolmadı
    assert k["sermaye_uyumsuz"] == 1 and k["63_uyumlu"] == 1


def test_belirsizlik_ve_cumle():
    rng = np.random.default_rng(1)
    d = pd.DataFrame({"f": rng.normal(0.1, 0.05, 200), "ay": np.repeat(range(20), 10), "kar": ["karli", "zarar"] * 100})
    o = t.ozet(d, "f", 300)
    assert t.cumle(o).endswith("olumlu işaret") and o["ortanca_a"][0] < o["ortanca"] < o["ortanca_a"][1]
    assert t.cumle(t.ozet(d.assign(f=d["f"] - 0.1), "f", 300)).startswith("tek başına")
    assert t.cumle(t.ozet(d.head(20), "f", 50)).startswith("örnek az")
    a = t.fark(d.assign(f=d["f"] + (d["kar"] == "karli") * 0.2), "f", 300)
    assert a[1] > 0.1
