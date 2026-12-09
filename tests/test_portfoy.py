from datetime import date

from src import portfoy


def test_birlestir_agirlikli_ortalama():
    p = portfoy.birlestir([
        {"kod": "thyao", "adet": 100, "maliyet": 300, "tarih": "2026-06-01"},
        {"kod": "THYAO", "adet": 100, "maliyet": 200, "tarih": "2026-03-01"},
        {"kod": "X", "adet": 0, "maliyet": 10},
    ])
    assert len(p) == 1
    assert p[0]["ort_maliyet"] == 250
    assert p[0]["tarih"] == date(2026, 3, 1)


def test_reel_getiri():
    assert abs(portfoy.reel_getiri(0.21, 0.21, 365)) < 1e-9
    assert portfoy.reel_getiri(0.10, 0.21, 365) < 0
    assert portfoy.reel_getiri(0.10, None, 365) is None


IYI = {"skor": 4.3, "hedef_potansiyel": 0.35, "ema40h_ustunde": True, "goreceli_guc_26h": 0.1,
       "rsi_haftalik": 55, "tutma_gun": 60, "reel_kar_zarar": 0.02, "agirlik": 0.1}


def test_ekle():
    assert portfoy.karar(IYI)["oneri"] == "EKLE"


def test_tez_bozuldu_cik():
    k = portfoy.karar({**IYI, "skor": 2.1})
    assert k["oneri"] == "ÇIK" and "skor" in k["gerekce"]


def test_hedefe_ulasti_azalt():
    assert portfoy.karar({**IYI, "hedef_potansiyel": -0.02})["oneri"] == "AZALT"


def test_alti_ay_enflasyon_gerisinde_azalt():
    k = portfoy.karar({**IYI, "skor": 3.6, "tutma_gun": 200, "reel_kar_zarar": -0.05})
    assert k["oneri"] == "AZALT" and "6. ay" in k["gerekce"]


def test_tersine_ruzgar_uyarisi_ve_azalt():
    k = portfoy.karar({**IYI, "skor": 3.2, "ema40h_ustunde": False, "goreceli_guc_26h": -0.1})
    assert k["oneri"] == "AZALT"
    assert any("tersine rüzgar" in u for u in k["uyarilar"])


def test_trend_bozuk_ama_skor_iyi_tut():
    k = portfoy.karar({**IYI, "ema40h_ustunde": False})
    assert k["oneri"] == "TUT" and k["uyarilar"]


def test_on_iki_ay():
    assert portfoy.karar({**IYI, "skor": 3.2, "tutma_gun": 380})["oneri"] == "ÇIK"
    assert portfoy.karar({**IYI, "tutma_gun": 380})["oneri"] == "AZALT"


def test_asiri_agirlik():
    assert portfoy.karar({**IYI, "agirlik": 0.4})["oneri"] == "AZALT"


def test_rapor_bos():
    import pandas as pd
    assert "pozisyon yok" in portfoy.rapor(pd.DataFrame())


def test_tek_pozisyonda_agirlik_kurali_yok():
    k = portfoy.karar({**IYI, "agirlik": 1.0, "agirlik_kurali": False})
    assert k["oneri"] == "EKLE" and "pay" not in k["gerekce"]


def test_zararda_trend_bozuk_skor_iyi_tut():
    # THYAO örneği: maliyet 340, fiyat 310,5, 0 gün; tek pozisyon
    d = {"skor": 3.6, "hedef_potansiyel": 0.3, "ema40h_ustunde": True, "tutma_gun": 0,
         "kar_zarar": 310.5 / 340 - 1, "agirlik": 1.0, "agirlik_kurali": False}
    assert portfoy.karar(d)["oneri"] == "TUT"


def test_piyasa_dususte_ekle_yerine_tut():
    k = portfoy.karar({**IYI, "piyasa_rejimi": "dusus"})
    assert k["oneri"] == "TUT" and "piyasa düşüşte" in k["gerekce"]


def test_ortalama_skor_kullanilir():
    # Bugünkü skor 2,3 ama son 4 taramanın ortalaması 3,6: tek günlük düşüş ÇIK üretmez
    assert portfoy.karar({**IYI, "skor": 2.3, "skor_ort": 3.6})["oneri"] != "ÇIK"
    assert portfoy.karar({**IYI, "skor": 4.3, "skor_ort": 2.2})["oneri"] == "ÇIK"


def test_agirlik_siniri_hisse_sayisina_gore():
    # 3 hisse: sınır max(%15, 1,5/3=%50); %40 pay AZALT değil
    assert portfoy.karar({**IYI, "agirlik": 0.40, "pozisyon_sayisi": 3})["oneri"] == "EKLE"
    assert portfoy.karar({**IYI, "agirlik": 0.40, "pozisyon_sayisi": 10})["oneri"] == "AZALT"


def test_sektor_yogunlugu_ekleme_engeller():
    k = portfoy.karar({**IYI, "sektor_agirlik": 0.45, "sektor_adi": "Enerji"})
    assert k["oneri"] == "TUT" and any("sektör yoğunluğu" in u for u in k["uyarilar"])


def test_reel_getiri_gerceklesen_tufe():
    assert abs(portfoy.reel_getiri(0.10, 0.30, 365, donem_enf=0.10)) < 1e-12


def test_bedelsiz_duzelt_adet_ve_maliyet():
    from datetime import date
    from src.portfoy import bedelsiz_duzelt, birlestir

    kaynak = lambda kod: [(date(2026, 3, 10), 1.0), (date(2026, 9, 1), 0.2)] if kod == "AAA" else []
    poz = [{"kod": "AAA", "adet": 100, "maliyet": 50, "tarih": "2026-01-05"},   # iki bedelsizi de alır
           {"kod": "AAA", "adet": 10, "maliyet": 40, "tarih": "2026-03-10"},    # bölünme günü alınmış: almaz ilkini
           {"kod": "BBB", "adet": 5, "maliyet": 10, "tarih": "2026-01-05"}]
    d = bedelsiz_duzelt(poz, date(2026, 12, 8), kaynak=kaynak)
    assert d[0]["adet"] == 240 and abs(d[0]["maliyet"] - 50 / 2.4) < 1e-9
    assert len(d[0]["bedelsiz"]) == 2
    assert d[1]["adet"] == 12 and abs(d[1]["maliyet"] - 40 / 1.2) < 1e-9
    assert d[2]["adet"] == 5 and d[2]["bedelsiz"] == []
    b = birlestir(d)[0]
    assert b["adet"] == 252 and abs(b["tutar"] - (100 * 50 + 10 * 40)) < 1e-6   # toplam maliyet değişmez
    assert len(b["bedelsiz"]) == 3


def test_bedelsiz_gelecek_ve_tarihsiz():
    from datetime import date
    from src.portfoy import bedelsiz_duzelt

    kaynak = lambda kod: [(date(2027, 1, 10), 1.0), (date(2025, 1, 1), 1.0)]
    d = bedelsiz_duzelt([{"kod": "AAA", "adet": 100, "maliyet": 50, "tarih": "2026-01-05"},
                         {"kod": "AAA", "adet": 1, "maliyet": 50, "tarih": ""}], date(2026, 12, 8), kaynak=kaynak)
    assert d[0]["adet"] == 100 and d[0]["maliyet"] == 50 and d[0]["bedelsiz"] == []
    assert d[1]["adet"] == 1 and "tarihi yok" in d[1]["bedelsiz"][0]


def test_bedelsizler_kaynak_hatasi(monkeypatch):
    import borsapy as bp
    from src.portfoy import bedelsizler

    class T:
        def __init__(self, kod):
            pass

        @property
        def splits(self):
            raise RuntimeError("ağ yok")

    monkeypatch.setattr(bp, "Ticker", T)
    assert bedelsizler("AAA") == []


def test_bedelsizler_oran():
    import pandas as pd
    import borsapy as bp
    from datetime import date
    from src.portfoy import bedelsizler

    df = pd.DataFrame({"Capital": [2e9, 1e9], "RightsIssue": [0.0, 50.0], "BonusFromCapital": [80.0, 0.0],
                       "BonusFromDividend": [20.0, 0.0]}, index=pd.to_datetime(["2026-03-10", "2025-05-01"]))

    class T:
        def __init__(self, kod):
            self.splits = df

    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(bp, "Ticker", T)
    try:
        assert bedelsizler("AAA") == [(date(2026, 3, 10), 1.0)]   # bedelli hariç
    finally:
        mp.undo()
