from src import sektor_eslesme as se


def test_ad_kurali_var_olan_eslemeye_dokunmaz_eksikleri_tamamlar():
    harita = {"THYAO": "Ulaştırma", "ABCHO": "Banka"}
    adlar = {"THYAO": "TÜRK HAVA YOLLARI", "XYZGY": "XYZ GAYRİMENKUL YATIRIM ORTAKLIĞI A.Ş.",
             "ABCBN": "ABC BANKASI A.Ş.", "NOPE": "BİLİNMEYEN A.Ş.", "ABCHO": "ABC HOLDİNG A.Ş."}
    t = se.tamamla(harita, adlar)
    assert t["THYAO"] == "Ulaştırma" and t["ABCHO"] == "Banka"   # ad kuralı endeks eşlemesini değiştirmez
    assert t["XYZGY"] == "GYO" and t["ABCBN"] == "Banka"
    assert "NOPE" not in t


def test_elle_esleme_endeks_eslemesini_gecersiz_kilar():
    # BIST, TAVHL (havalimanı) ve SISE'yi (cam) yalnızca XHOLD'a koyar; evren haritası "Holding" der
    harita = {"TAVHL": "Holding", "SISE": "Holding", "KCHOL": "Holding"}
    t = se.tamamla(harita, {"TAVHL": "TAV HAVALİMANLARI HOLDİNG A.Ş."})
    assert t["TAVHL"] == "Ulaştırma"
    assert t["SISE"] == "Taş, toprak (çimento)"
    assert t["KCHOL"] == "Holding"


def test_elle_esleme_once_gelir():
    t = se.tamamla({}, {"KTLEV": "KATILIMEVİM TASARRUF FİNANSMAN A.Ş.", "MPARK": "MLP SAĞLIK HİZMETLERİ A.Ş."})
    assert t["KTLEV"] == "Finansal kiralama/faktoring" and t["MPARK"] == "Sağlık"
    assert t["ASELS"] == "Metal eşya, makine"   # elle tabloda, adı verilmese de


def test_elle_esleme_gruplari_bilinen_gruplardan():
    from src.evren import SEKTOR_ENDEKSLERI

    gecerli = set(SEKTOR_ENDEKSLERI.values()) | {"Sağlık"}
    assert set(se.elle_esleme().values()) <= gecerli
    assert {g for _, g in se.AD_KURALLARI} <= gecerli
