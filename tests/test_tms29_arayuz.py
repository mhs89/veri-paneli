"""Şirket raporu ve temel özet: TMS 29 tek çeyrek / son 12 ay düzeltmesi (src/tms29)."""
import pandas as pd
import pytest

from src import sirket_raporu as sr, temel_ozet, tms29


@pytest.fixture(autouse=True)
def kendi_birimi(monkeypatch):
    # Bu testler "her rakam kendi dönem sonu TL'sinde" varsayımıyla yazıldı (kayıt birimi modeli
    # tests/test_tms29.py içinde ayrıca test edilir).
    monkeypatch.setattr(tms29, "BIRIM_MODELI", "kendi")


@pytest.fixture
def endeks():
    # Her çeyrek %10 enflasyon: 2025Q1 = 1.0 ... (çeyrek sonu endeksi)
    p, sonuc = 1.0, {}
    for y in (2024, 2025, 2026):
        for c in (1, 2, 3, 4):
            sonuc[tms29.anahtar(y, c)] = p
            p *= 1.1
    tms29.ayarla(sonuc, "deneme")
    yield sonuc
    tms29.ayarla(None)


def test_ceyreklestir_tms29_doneminde_onceki_ceyregi_tasir(endeks):
    # Birikimli: 2025Q1=100 (Mart TL), Q2=220 (Haziran TL). Mart'ın 100'ü Haziran TL'siyle 110 eder.
    sonuc = sr.ceyreklestir([220.0, 100.0], ["2025Q2", "2025Q1"])
    assert sonuc[0] == pytest.approx(110.0) and sonuc[1] == 100.0


def test_ceyreklestir_tufe_yokken_eski_basit_hesap():
    tms29.ayarla(None)
    assert sr.ceyreklestir([220.0, 100.0, None], ["2025Q2", "2025Q1", "2024Q4"]) == [120.0, 100.0, None]
    assert sr.ceyreklestir([5.0, 3.0], ["2025", "2024"]) == [5.0, 3.0]  # çeyrek değilse dokunmaz


def test_temel_ozet_son12_ay_ayni_tl_ile(endeks):
    sutunlar = ["2025Q2", "2025Q1", "2024Q4", "2024Q3", "2024Q2", "2024Q1"]
    # Satış birikimli; 2024 yıllık 400, 2024 6 aylık 180, 2025 6 aylık 300
    df = pd.DataFrame([[300.0, 140.0, 400.0, 280.0, 180.0, 80.0]], index=["Satış Gelirleri"], columns=sutunlar)
    beklenen = tms29.ttm({tms29.anahtar(*sr.donem_coz(c)): v for c, v in zip(sutunlar, df.iloc[0])}, 2025, 2)
    assert temel_ozet._son12(df, temel_ozet.SATIS) == pytest.approx(beklenen)
    # Dört tek çeyreği toplamak (eski yöntem) farklı birimleri toplar: sonuç farklıdır
    eski = temel_ozet._ttm(temel_ozet._seri(df, temel_ozet.SATIS))
    assert eski is None or abs(eski - beklenen) > 1


def test_veri_notlari_listesi():
    import streamlit_app as app

    assert app.veri_notlari({"veri_notlari": "Negatif özkaynak: PD/DD puanlanmadı; Negatif FAVÖK: x"}) == [
        "Negatif özkaynak: PD/DD puanlanmadı", "Negatif FAVÖK: x"]
    assert app.veri_notlari({"veri_notlari": ""}) == [] and app.veri_notlari(None) == []


def test_orta_deger_satiri_yon_ve_oran_acik():
    import streamlit_app as app
    s = app.orta_deger_satiri(0.75, 0.94)   # PEKGY: fiyat orta değerin %25 üstünde
    assert "0,75" in s and "%25 üstünde" in s and "-" not in s.split("TL")[0]
    assert "%20 altında" in app.orta_deger_satiri(10.0, 8.0)
    assert app.orta_deger_satiri(None, 1.0) is None
