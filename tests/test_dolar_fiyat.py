"""Dolar fiyatı (src/dolar_fiyat.py): kur eşleşmesi, haftalık seri, kendi geçmişine göre yeri (ağ yok)."""
import pandas as pd
import pytest

from src import dolar_fiyat as df_


def _seri(degerler, bas="2010-01-01"):
    t = pd.date_range(bas, periods=len(degerler), freq="W-FRI")
    return pd.DataFrame({"tarih": t, "tl": degerler, "kur": 1.0, "dolar": [float(v) for v in degerler]})


def test_haftanin_son_gunu_ayni_gunun_kuruyla():
    g = pd.bdate_range("2026-01-05", periods=8)           # pazartesi; ikinci hafta çarşambada biter
    d = df_.seri(pd.Series(range(10, 18), g, dtype=float), pd.Series([40.0 + i for i in range(8)], g))
    assert list(d["tarih"]) == [g[4], g[7]] and d["dolar"].tolist() == [14 / 44, 17 / 47]


def test_eski_kurla_cevrilmez_ve_2005_oncesi_alinmaz():
    g = pd.to_datetime(["2004-12-30", "2005-01-07", "2005-03-04", "2005-06-03"])
    d = df_.seri(pd.Series([1.0, 2.0, 3.0, 4.0], g), pd.Series([1.0, 1.0], pd.to_datetime(["2004-12-30", "2005-03-03"])))
    assert d["tl"].tolist() == [3.0]
    assert df_.seri(pd.Series([2.0], g[1:2]), pd.Series(dtype=float)).empty


@pytest.mark.parametrize("son,yer", [(5, "düşük"), (50, "ortalarda"), (95, "yüksek")])
def test_kendi_gecmisine_gore_yeri(son, yer):
    o = df_.ozet(_seri([1 + i % 100 for i in range(400)] + [son]))
    assert o["yargi"] == f"Dolarda kendi geçmişine göre {yer}." and o["ek"].startswith("2010 yılından beri haftaların %")


def test_uclar_ve_yazim():
    o = df_.ozet(_seri([2.0] * 200 + [0.5] + [1.0] * 10))
    assert o["en_cok"][0] == 2.0 and o["en_az"][0] == 0.5 and "bugün onun %50 altında; en düşük 0,50 $" in o["ek"]
    assert df_.ozet(_seri([2.0] * 200 + [1.0]))["ek"].count("düşük") == 0          # bugün en düşükse ikinci kez yazmaz
    assert "bundan ucuz olduğu hafta yok" in df_.ozet(_seri([2.0] * 200 + [1.0]))["ek"]
    assert "hep bundan ucuzdu" in df_.ozet(_seri([2.0] * 200 + [3.0]))["ek"]
    assert [df_.dolar_yaz(v) for v in (1234.5, 123.4, 2.3, 0.0312, 0.00213)] == ["1.234 $", "123,4 $", "2,30 $", "0,031 $", "0,0021 $"]


def test_kisa_gecmiste_yargi_yok():
    o = df_.ozet(_seri([1.0, 2.0] * 50))
    assert o["yargi"].startswith("Geçmişi kısa") and df_.ozet(_seri([1.0])) is None


def test_alim_isareti_gibi_okunmaz():
    assert "alım nedeni değildir" in df_.UYARI and "puana girmez" in df_.UYARI
