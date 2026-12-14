import pytest
import numpy as np
import pandas as pd

from src import sektor_durumu, seviyeler


def _gunluk(fiyatlar):
    idx = pd.bdate_range("2024-01-01", periods=len(fiyatlar))
    c = pd.Series(fiyatlar, idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1000}, index=idx)


def test_yukselen_trendde_destege_donus_alim_bolgesi():
    # 2 yıl dalgalı yükseliş, sonra destek civarına geri çekilme
    t = np.arange(520)
    fiyat = 100 + t * 0.2 + 8 * np.sin(t / 15)
    s = seviyeler.seviye_analizi(_gunluk(fiyat))
    assert s["destekler"] and s["direncler"] is not None
    assert all(d["seviye"] < s["fiyat"] for d in s["destekler"])
    assert all(d["seviye"] > s["fiyat"] for d in s["direncler"])
    assert s["asagi_hedef"] < s["fiyat"]
    assert s["bolge"] in {"Alım bölgesi", "Trend yukarı (desteğe uzak)", "Pahalı / uzak"}


def test_dusen_trend():
    t = np.arange(520)
    fiyat = 300 - t * 0.4 + 5 * np.sin(t / 10)
    s = seviyeler.seviye_analizi(_gunluk(fiyat))
    assert s["bolge"] == "Trend aşağı"
    assert "aşağı" in s["yorum"].lower()
    assert "Destekler" in seviyeler.metin(s)


def test_kumele():
    k = seviyeler._kumele([100, 101, 102, 120])
    assert len(k) == 2 and k[0][1] == 3


def test_kap_etiketi():
    assert sektor_durumu.kap_etiketi("Payların Geri Alınmasına İlişkin Bildirim") == ("Pay geri alımı", "olumlu")
    assert sektor_durumu.kap_etiketi("Haber ve Söylentilere İlişkin Açıklama") is None


def test_sektor_endeksi_geride():
    idx = pd.date_range("2025-01-03", periods=60, freq="W-FRI")
    xu = pd.Series(np.linspace(100, 160, 60), idx)
    sek = pd.Series(np.r_[np.linspace(100, 150, 47), np.linspace(150, 120, 13)], idx)
    u = sektor_durumu.endeks_uyarilari(sek, xu, "GYO")
    metin = " ".join(x["metin"] for x in u)
    assert any(x["tur"] == "olumsuz" for x in u) and "gerisinde" in metin


def test_duyarlilik_yaml():
    assert any("faiz" in d.lower() for d in sektor_durumu.duyarliliklar("GYO"))


def _s(fiyat, ort40h, destek=None):
    return {"fiyat": fiyat, "ort40h": ort40h,
            "destekler": [{"seviye": destek, "test": 2, "uzaklik": destek / fiyat - 1}] if destek else []}


def test_giris_zamani_piyasa_kapisi_yalniz_bilgi():
    g = seviyeler.giris_zamani(_s(423, 421, 409), "dusus")
    # Kapı testte elendi: alımı durdurmaz, yalnız bilgi notu ekler
    assert g["durum"] == "uygun" and "piyasa kapısı" not in g["baslik"]
    assert g["giris_alt"] == 409 and g["giris_ust"] == round(409 * 1.04, 2)
    assert "Giriş bölgesi 409.00" in g["aciklama"] and "yalnız bilgidir" in g["aciklama"]
    assert "yalnız bilgidir" not in seviyeler.giris_zamani(_s(423, 421, 409), "yukselis")["aciklama"]


def test_giris_zamani_teknik_toparlanma_bekleniyor():
    g = seviyeler.giris_zamani(_s(400, 421, 380), "yukselis")
    assert g["durum"] == "bekle" and "toparlanma" in g["baslik"]
    assert g["teyit_seviyesi"] == 421 and "421.00 üstüne" in g["aciklama"]


def test_giris_zamani_uygun_ve_uzak():
    assert seviyeler.giris_zamani(_s(430, 421, 415), "yukselis")["durum"] == "uygun"
    uzak = seviyeler.giris_zamani(_s(560, 421, 500), "yukselis")
    assert uzak["durum"] == "bekle" and "uzak" in uzak["baslik"]
    # piyasa yönü bilinmiyorsa uyarıyla uygun
    b = seviyeler.giris_zamani(_s(430, 421, 415), None)
    assert b["durum"] == "uygun" and "bilinmiyor" in b["aciklama"]


def test_giris_zamani_veri_yok():
    assert seviyeler.giris_zamani({"fiyat": 10, "destekler": []}, "yukselis")["durum"] == "bilinmiyor"


def test_seviye_analizi_ort40h_doner():
    t = np.arange(520)
    s = seviyeler.seviye_analizi(_gunluk(100 + t * 0.2))
    assert s["ort40h"] is not None and s["ort40h"] < s["fiyat"]


def test_tek_40h_ortalama_kapi_ile_ayni():
    """Hisse sayfasındaki 40h ortalama ile kapının 40h ortalaması aynı fonksiyondan (basit ortalama) gelir."""
    from src import teknik
    t = np.arange(520)
    g = _gunluk(100 + t * 0.2 + 5 * np.sin(t / 9))
    s = seviyeler.seviye_analizi(g)
    beklenen = float(teknik.ortalama_40h(teknik.haftaliga_cevir(g)["Close"]).iloc[-1])
    assert s["ort40h"] == pytest.approx(beklenen)
    assert teknik.piyasa_durumu(g)["ort40h"] == pytest.approx(beklenen)
    assert "ema40h" not in s and s["veri_tarihi"] is not None
    assert f"{beklenen:.2f}" in seviyeler.metin(s)
