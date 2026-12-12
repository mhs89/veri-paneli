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


def test_bilanco_surprizi(monkeypatch):
    # Enflasyon düzeltmesiz aritmetik: ağdan TÜFE yüklenmesin, başka testten endeks sızmasın
    from src import tms29
    monkeypatch.setattr(tms29, "_ENDEKS", None)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: False)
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



def test_dusen_bicak_etiketi():
    endeks = _seri([(400, 0.0)])
    k = _seri([(250, 0.0), (150, -0.002)])   # son 6 ayda endeksin gerisinde ve 200 günlük ortalamanın altında
    o = et.fiyat_olcumleri(k, endeks)
    assert o["gg6"] < 0 and o["ort200_ustu"] is False
    assert et.dusen_bicak({**o, "reel_kar": -0.27}) is True
    assert et.dusen_bicak({**o, "reel_kar": 0.05}) is False           # kâr artıyorsa bıçak değil
    assert et.dusen_bicak({**o, "reel_kar": None}) is None            # kâr bilinmiyorsa etiket yok
    yukselen = et.fiyat_olcumleri(_seri([(250, 0.0), (150, 0.002)]), endeks)
    assert et.dusen_bicak({**yukselen, "reel_kar": -0.27}) is False   # fiyat güçlüyse bıçak değil
    assert et.ana_etiket({**o, "reel_kar": -0.27}) == "Düşen bıçak"
    assert "%-27" in et.aciklama("Düşen bıçak", {**o, "reel_kar": -0.27})
    assert "Düşen bıçak" in et.ETIKETLER


def test_reel_kar_degisim_tufe_yoksa_yok(monkeypatch):
    from src import tms29
    monkeypatch.setattr(tms29, "carpan", lambda *a, **k: None)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: False)
    assert et.reel_kar_degisim({"net": {"2025Q1": 10}}, 2025, 1) is None


def test_ana_etiket_her_hisseye_tek_ad():
    guclu = {"gg6": 0.2, "ort200_ustu": True}
    zayif = {"gg6": -0.2, "ort200_ustu": False}
    karisik = {"gg6": 0.2, "ort200_ustu": False}
    assert et.ana_etiket({**guclu, "reel_kar": 0.3}) == "Potansiyelli"
    assert et.ana_etiket({**karisik, "reel_kar": 0.3}) == "Sabır isteyen"
    assert et.ana_etiket({**zayif, "reel_kar": 0.3}) == "Sabır isteyen"
    assert et.ana_etiket({**zayif, "reel_kar": -0.3}) == "Düşen bıçak"
    assert et.ana_etiket({**karisik, "reel_kar": -0.3}) == "Fiyat kârın önünde"
    assert et.ana_etiket({**guclu, "reel_kar": -0.3}) == "Fiyat kârın önünde"
    assert et.ana_etiket({**guclu, "reel_kar": None}) == "Veri eksik"
    assert et.ana_etiket({"reel_kar": 0.3}) == "Veri eksik"                       # fiyat verisi yok
    assert et.ana_etiket({**zayif, "reel_kar": -0.3}, ["Spekülatif / sert hareketli"]) == "Spekülatif / sert hareketli"
    for ad in ("Potansiyelli", "Sabır isteyen", "Fiyat kârın önünde", "Veri eksik", "Düşen bıçak"):
        assert ad in et.ETIKETLER and et.aciklama(ad, {**zayif, "reel_kar": -0.3})


def test_tum_etiketler_cakisma_yok():
    o = {"gg6": -0.2, "ort200_ustu": False, "reel_kar": -0.3}
    t = et.tum_etiketler(o, None, True, None)
    assert t == ["Düşen bıçak"]                                   # iki uyarı yan yana çıkmaz
    assert "değer tuzağı" in et.aciklama("Düşen bıçak", o)
    o2 = {"gg6": 0.2, "ort200_ustu": True, "reel_kar": 0.3}
    assert et.tum_etiketler(o2, None, True, None) == ["Potansiyelli", "Değer tuzağı"]
