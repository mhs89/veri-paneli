import pandas as pd

from src import evren, sirket_raporu as sr, temel_skor as ts


def test_metal_esya_is_alanina_bolunur():
    alt = {"FROTO": "Otomotiv üreticileri", "EGEEN": "Otomotiv yan sanayi", "ARCLK": "Beyaz eşya ve elektronik",
           "ASTOR": "Elektrik ekipmanı (trafo, şalt, pano, kablo)"}
    assert evren.puan_grubu("FROTO", "Metal eşya, makine", alt) == "Metal eşya, makine: Otomotiv"
    assert evren.puan_grubu("EGEEN", "Metal eşya, makine", alt) == "Metal eşya, makine: Otomotiv"
    assert evren.puan_grubu("ARCLK", "Metal eşya, makine", alt) == "Metal eşya, makine: Beyaz eşya"
    assert evren.puan_grubu("ASTOR", "Metal eşya, makine", alt) == "Metal eşya, makine: Enerji ekipmanı"
    assert evren.puan_grubu("XYZ", "Metal eşya, makine", alt) == "Metal eşya, makine: makine ve diğer"
    assert evren.puan_grubu("BRISA", "Kimya, petrol, plastik", alt) == "Kimya, petrol, plastik"
    assert evren.puan_grubu("ABC", None, alt) == "diğer"


def test_gyo_fk_puana_katilmaz():
    gp = {"fk": 5.0, "pddd": 1.0}
    gyo = ts.grup_puanlari({"sektor_grubu": "GYO"}, gp)["degerleme"]
    diger = ts.grup_puanlari({"sektor_grubu": "Ulaştırma"}, gp)["degerleme"]
    assert gyo == 1.0 and diger == 3.0


def test_zararda_fk_ve_gyo_maddesi():
    m = sr.oran_yorumu("fk", -9.57, 10.0, 0.2)
    assert "Zararda" in m.metin and "-9" not in m.metin
    g = sr.gyo_fk_maddesi(4.2)
    assert g.durum == "bilinmiyor" and "yalnız bilgi" in g.metin
    assert sr.gyo_mu("GYO") and sr.gyo_mu("Gayrimenkul Yatırım Ortaklıkları") and not sr.gyo_mu("Ulaştırma")


def test_sektor_tablosu_ad_ve_zararda():
    t = pd.DataFrame({"name": ["", None, "Şok"], "fk": [-9.57, 12.346, 8.0]}, index=["SOKM", "BIMAS", "MGROS"])
    d = sr.sirket_adi_doldur(t, {"SOKM": "ŞOK MARKETLER", "BIMAS": "BİM"})
    assert list(d["name"]) == ["ŞOK MARKETLER", "BİM", "Şok"]
    b = sr.sektor_tablosu_bicimle(d)
    assert list(b["fk"]) == ["Zararda", 12.35, 8.0]
    assert "name" in sr.sirket_adi_doldur(pd.DataFrame({"fk": [1.0]}, index=["A"]), {"A": "Adı"})


def test_ad_listesi_yalniz_gerekirse_cagrilir():
    cagri = []
    t = pd.DataFrame({"name": ["Dolu"], "fk": [1.0]}, index=["A"])
    sr.sirket_adi_doldur(t, lambda: cagri.append(1) or {})
    assert cagri == []
