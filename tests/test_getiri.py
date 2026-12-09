import pytest

from src import getiri

V = {"enflasyon_12ay": 0.21, "katilim_fonu_12ay": 0.33}


def test_potansiyel():
    p = getiri.potansiyel_hesapla({"hedef_potansiyel": 0.40}, V)
    assert p["pot_reel"] == pytest.approx(1.40 / 1.21 - 1)
    assert p["fona_gore"] == pytest.approx(1.40 / 1.33 - 1)
    assert p["risk_odul"] == pytest.approx(4.0)


def test_potansiyel_yok():
    assert getiri.potansiyel_hesapla({}, V)["pot_reel"] is None


def test_konsensus_ve_uyum():
    assert getiri.kurum_konsensusu({"kurum_al": 15, "kurum_tut": 2, "kurum_sat": 0}) == "AL"
    assert getiri.kurum_konsensusu({"kurum_al": 1, "kurum_tut": 1, "kurum_sat": 3}) == "SAT"
    assert getiri.kurum_konsensusu({"isyatirim_oneri": "tut"}) == "TUT"
    assert getiri.kurumla_uyum(4.0, "AL") == "Uyumlu"
    assert getiri.kurumla_uyum(2.0, "AL") == "Ters"
    assert getiri.kurumla_uyum(3.0, "AL") == "Kısmen"


def test_varsayim_fon_kodu_yok():
    v = getiri.varsayimlari_guncelle({"katilim_fonu_12ay": 0.33, "enflasyon_12ay": 0.21})
    assert v["katilim_fonu_12ay"] == 0.33 and v["katilim_fonu_kaynak"] == "varsayım"


def test_varsayim_fon_kodu(monkeypatch):
    monkeypatch.setattr(getiri, "fon_getirisi_12ay", lambda kod: 0.41)
    v = getiri.varsayimlari_guncelle({"katilim_fonu_12ay": 0.33, "katilim_fon_kodu": "XYZ"})
    # Fon kazancından %17,5 stopaj: çıta vergi sonrası net getiri
    assert abs(v["katilim_fonu_12ay"] - 0.41 * 0.825) < 1e-12 and v["katilim_fonu_12ay_brut"] == 0.41
    assert "TEFAS XYZ" in v["katilim_fonu_kaynak"] and "stopaj" in v["katilim_fonu_kaynak"]
