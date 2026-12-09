import numpy as np
import pandas as pd
import pytest

from src import geri_test as gt

KURAL = {"pozisyon_sayisi": 2, "donem_hafta": 4, "stop_yuzde": 0.10, "komisyon": 0.0,
         "goreceli_guc_hafta": 26, "ortalama_hafta": 40, "inceleme_hafta": 26, "max_tutma_hafta": 52}


def _seri(egim, n=200, seed=0, gurultu=0.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-01-01", periods=n, freq="W-FRI")
    c = 100 * np.exp(np.cumsum(egim + rng.normal(0, gurultu, n)))
    return pd.DataFrame({"Open": c, "Low": c * 0.99, "Close": c}, index=idx)


def test_guclu_hisse_secilir_ve_kazanir():
    endeks = _seri(0.002)["Close"]
    fiyatlar = {"GUCLU": _seri(0.01), "ZAYIF": _seri(-0.005), "ORTA": _seri(0.002)}
    s = gt.simule_et(fiyatlar, endeks, KURAL)
    kodlar = {i.kod for i in s.islemler}
    assert "GUCLU" in kodlar and "ZAYIF" not in kodlar
    assert s.ozsermaye.iloc[-1] > 100_000


def test_stop_calisir():
    endeks = _seri(0.002)["Close"]
    d = _seri(0.01)
    d.iloc[120:, :] = d.iloc[120:, :] * 0.5   # sert düşüş
    s = gt.simule_et({"A": d}, endeks, dict(KURAL, pozisyon_sayisi=1))
    stoplar = [i for i in s.islemler if i.neden == "stop"]
    assert stoplar and all(i.getiri >= -0.5 for i in stoplar)
    assert min(i.getiri for i in stoplar) <= -0.10 + 1e-9


def test_dusus_piyasasinda_alim_yok():
    endeks = _seri(-0.005)["Close"]
    s = gt.simule_et({"A": _seri(0.01)}, endeks, KURAL)
    assert s.islemler == [] and s.ozsermaye.iloc[-1] == pytest.approx(100_000)


def test_nakit_getirisi():
    endeks = _seri(-0.005)["Close"]
    nakit = pd.Series(0.005, index=endeks.index)
    s = gt.simule_et({"A": _seri(0.0)}, endeks, KURAL, nakit_getiri=nakit)
    assert s.ozsermaye.iloc[-1] == pytest.approx(100_000 * 1.005 ** len(endeks))


def test_ozet_metrikleri():
    seri = pd.Series([100, 120, 90, 150], index=pd.date_range("2021-01-01", periods=4, freq="365D"))
    assert gt.en_buyuk_dusus(seri) == pytest.approx(-0.25)
    assert gt.yillik_getiri(seri) == pytest.approx(1.5 ** (1 / ((seri.index[-1] - seri.index[0]).days / 365.25)) - 1)


def test_stopsuz_ve_enflasyon_incelemesi():
    endeks = _seri(0.002)["Close"]
    d = _seri(0.01)
    d.iloc[120:, :] = d.iloc[120:, :] * 0.5
    enf = pd.Series(np.cumprod(np.full(len(endeks), 1.006)), index=endeks.index)  # yıllık ~%36
    k = dict(KURAL, pozisyon_sayisi=1, stop_yuzde=None, inceleme_olcutu="enflasyon", dusus_satisi=False)
    s = gt.simule_et({"A": d}, endeks, k, enflasyon=enf)
    assert all(i.neden != "stop" for i in s.islemler)
    assert any("enflasyon" in i.neden or i.neden in {"süre doldu", "test sonu"} for i in s.islemler)


def test_ufuk_analizi():
    endeks = _seri(0.002, 300)["Close"]
    enf = pd.Series(np.cumprod(np.full(len(endeks), 1.003)), index=endeks.index)
    s = gt.simule_et({"A": _seri(0.01, 300)}, endeks, dict(KURAL, pozisyon_sayisi=1, stop_yuzde=None), enflasyon=enf)
    u = gt.ufuk_analizi(s, enf)
    assert set(u["Ufuk"]) == {"6 ay", "12 ay"}
    assert (u["Enflasyonu yenen"] == 1.0).all()


def test_sonraki_acilis_ve_likidite():
    import pandas as pd
    idx = pd.date_range("2020-01-03", periods=120, freq="W-FRI")
    endeks = pd.Series([100 * 1.002 ** i for i in range(120)], idx)

    def hisse(art, hacim):
        c = pd.Series([10 * (1 + art) ** i for i in range(120)], idx)
        return pd.DataFrame({"Open": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": hacim}, index=idx)

    fiyatlar = {"GUCLU_SIG": hisse(0.02, 1), "LIKIT": hisse(0.01, 1_000_000)}
    k = dict(KURAL, pozisyon_sayisi=1, likidite_ilk=1, giris="sonraki_acilis", kayma=0.003, stop_yuzde=None)
    s = gt.simule_et(fiyatlar, endeks, k)
    assert s.islemler and all(i.kod == "LIKIT" for i in s.islemler)  # sığ hisse elendi
    ilk = s.islemler[0]
    # alım bir sonraki haftanın açılışından (+kayma)
    beklenen = fiyatlar["LIKIT"].at[ilk.giris_tarihi, "Open"] * 1.003
    assert abs(ilk.giris - beklenen) < 1e-9
    s2 = gt.simule_et(fiyatlar, endeks, k, evren_kumesi={"GUCLU_SIG"})
    assert not s2.islemler  # likidite filtresi + evren kümesi kesişimi boş


def test_spek_filtre_eler():
    import numpy as np
    import pandas as pd
    idx = pd.date_range("2020-01-03", periods=120, freq="W-FRI")
    endeks = pd.Series([100 * 1.002 ** i for i in range(120)], idx)
    def h(art):
        c = pd.Series([10 * (1 + art) ** i for i in range(120)], idx)
        return pd.DataFrame({"Open": c, "Low": c * 0.99, "Close": c}, index=idx)
    fiyatlar = {"UCAN": h(0.05), "SAKIN": h(0.006)}   # UCAN 26 haftada ~%255
    k = dict(KURAL, pozisyon_sayisi=1, stop_yuzde=None, spek_filtre={"max_getiri_26h": 1.0, "max_oynaklik": 0.7})
    s = gt.simule_et(fiyatlar, endeks, k)
    assert s.islemler and all(i.kod == "SAKIN" for i in s.islemler)


def test_kar_al():
    import pandas as pd
    idx = pd.date_range("2020-01-03", periods=120, freq="W-FRI")
    endeks = pd.Series([100 * 1.002 ** i for i in range(120)], idx)
    c = pd.Series([10 * 1.02 ** i for i in range(120)], idx)
    fiyatlar = {"A": pd.DataFrame({"Open": c, "Low": c * 0.99, "Close": c}, index=idx)}
    s = gt.simule_et(fiyatlar, endeks, dict(KURAL, pozisyon_sayisi=1, stop_yuzde=None, kar_al=0.4))
    kar = [i for i in s.islemler if i.neden.startswith("kâr hedefi")]
    assert kar and all(0.4 <= i.getiri < 0.5 for i in kar)


def test_ozet_strateji_adi_kisa_kiyasta_dogru():
    import pandas as pd
    from src import geri_test as gt
    idx = pd.date_range("2020-01-03", periods=120, freq="W-FRI")
    oz = pd.Series(range(100, 220), idx, dtype=float)
    s = gt.Sonuc(ozsermaye=oz, islemler=[]) if hasattr(gt, "Sonuc") else None
    kisa = pd.Series(1.0, idx[60:])
    t = gt.ozet(s, {"Gram altın": kisa}, strateji="Spekülatifler hariç")
    assert t["Strateji"].iloc[0] == "Spekülatifler hariç"
    assert any(x.startswith("Spekülatifler hariç (") for x in t["Strateji"])


def test_ortalamadan_uzaksa_bekle():
    # Güçlü yükselen hisse 40 haftalık ortalamanın çok üstünde: kural varken alınmaz
    endeks = _seri(0.002)["Close"]
    fiyatlar = {"UZAK": _seri(0.02)}
    s = gt.simule_et(fiyatlar, endeks, dict(KURAL, stop_yuzde=None))
    assert s.islemler
    s2 = gt.simule_et(fiyatlar, endeks, dict(KURAL, stop_yuzde=None, max_ort_uzaklik=0.25))
    assert all(i.kod != "UZAK" for i in s2.islemler) or len(s2.islemler) < len(s.islemler)
