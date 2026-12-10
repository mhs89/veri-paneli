import pytest
import numpy as np
import pandas as pd

from src import emtia

KURAL = emtia.ayarlari_oku()["sinyal"]


def _seri(degerler):
    return pd.Series(degerler, index=pd.date_range("2022-01-07", periods=len(degerler), freq="W-FRI"), dtype=float)


def test_dipten_donus():
    yukari = list(np.linspace(100, 200, 80))
    dusus = list(np.linspace(200, 150, 15))
    a = emtia.analiz_et("X", _seri(yukari + dusus + [172]), KURAL)
    assert a.zirveden < -0.10
    assert a.sinyal.startswith("Alım bölgesi (dipten") or a.sinyal.startswith("Dip arıyor")


def test_asiri_yukselis_pahali():
    a = emtia.analiz_et("X", _seri(list(np.linspace(100, 110, 60)) + list(np.linspace(110, 170, 12))), KURAL)
    assert a.sinyal == "Pahalı / bekle"


def test_dusus_trendi():
    a = emtia.analiz_et("X", _seri(list(np.linspace(200, 120, 90))), KURAL)
    assert a.sinyal in {"Trend aşağı", "Dip arıyor (henüz dönüş yok)"}


def test_reel_kur():
    usd = _seri(list(np.linspace(30, 36, 60)))  # son 52 haftada ~%17 artış
    assert "değer kazanmış" in emtia.reel_kur_yorumu(usd, 0.32)
    assert emtia.reel_kur_yorumu(usd, None) is None


def test_rapor():
    a = emtia.analiz_et("Ons", _seri(list(np.linspace(100, 150, 80))), KURAL)
    metin = emtia.rapor([a], ["ek bilgi"], emtia.ayarlari_oku())
    assert "Ons" in metin and "ek bilgi" in metin and "Sinyaller nasıl okunur" in metin


def test_ons_turet():
    import pandas as pd
    from src import emtia
    idx = pd.date_range("2026-01-02", periods=3, freq="W-FRI")
    s = emtia.ons_turet({"gram-altin": pd.Series([4000.0, 4100, 4200], idx), "USD": pd.Series([40.0, 41, 42], idx)})
    assert abs(s.iloc[0] - 100 * 31.1035) < 1e-6


def test_ons_gumus_turet():
    import pandas as pd
    from src import emtia, piyasa
    idx = pd.date_range("2026-01-02", periods=3, freq="W-FRI")
    gram, usd = pd.Series([90.0, 93.0, 96.0], idx), pd.Series([42.0, 42.5, 43.0], idx)
    ons = emtia.ons_turet({"gram-gumus": gram, "USD": usd}, "gram-gumus")
    assert ons.iloc[-1] == pytest.approx(96.0 / 43.0 * 31.1035)
    assert piyasa.ons_turet(gram, usd).iloc[-1] == pytest.approx(ons.iloc[-1])
    assert any(k[3] == "ons-gumus" for k in piyasa.KALEMLER) and piyasa.TURET_KAYNAK["ons-gumus"] == "gram-gumus"
