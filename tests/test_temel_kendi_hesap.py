from src import temel_ozet as to


def _o():
    return {"fk": 2.30, "pddd": 0.60, "fd_favok": None, "odenmis_sermaye": 2.5e9,
            "defter_degeri_hisse": None, "hbk": None}


def test_kendi_hesap_bos_alanlari_doldurur():
    satir = {"oran_kaynak": "hesap", "son_ceyrek": "2026Q3", "fk": 1.82, "pddd": 0.58, "fd_favok": None,
             "net_soy": 9.6e9, "ozkaynak": 30e9, "fk_isy": 2.30, "fk_yahoo": 1.82, "pddd_isy": 0.60}
    o = to.kendi_hesabimizla(_o(), satir)
    assert o["fk"] == 1.82 and o["kaynak"] == "kendi hesabımız"
    assert abs(o["defter_degeri_hisse"] - 12.0) < 1e-9 and abs(o["hbk"] - 3.84) < 1e-9
    notu = to.kontrol_notu(o)
    assert "2026Q3" in notu and "İş Yatırım'da 2,30" in notu


def test_hesap_yoksa_kart_degismez():
    o = to.kendi_hesabimizla(_o(), {"oran_kaynak": "isy", "fk": 9.0})
    assert o["fk"] == 2.30 and o["kaynak"] == "İş Yatırım"
    assert "hazır değeri" in to.kontrol_notu(o)
    assert to.kendi_hesabimizla(_o(), None)["fk"] == 2.30


def test_temel_kartinda_bos_alan_kalmaz():
    """Bankada da (UFRS) kendi hesabı varsa kartın sayısal alanlarından hiçbiri boş kalmaz."""
    satir = {"oran_kaynak": "hesap", "fk": 5.0, "pddd": 1.0, "net_soy": 1e9, "ozkaynak": 5e9}
    o = to.kendi_hesabimizla(_o(), satir)
    assert all(o[a] is not None for a in ("fk", "pddd", "defter_degeri_hisse", "hbk", "odenmis_sermaye"))


def test_favok_notu_holding_ve_banka():
    assert "Holdingde" in to.favok_notu(False, "Holding")
    assert "Banka" in to.favok_notu(True, None)
    assert to.favok_notu(False, "Enerji") == ""


def test_katilim_bankasi_tekil_ozkaynak():
    import pandas as pd
    from src import oranlar
    df = pd.DataFrame({"2026Q3": [5.0, 30e9, 4.0e9]},
                      index=["8.1 Özkaynak Yöntemine Göre Muhasebeleştirilenler", "ÖZKAYNAK", "23.1 Grubun Karı/Zararı"])
    k = oranlar.kalemleri_ayikla(df, "banka")
    assert k["ozkaynak"]["2026Q3"] == 30e9 and k["ana_net"]["2026Q3"] == 4.0e9
    bil = pd.DataFrame({"2026Q3": [5.0, 30e9, 2.5e9]},
                       index=["8.1 Özkaynak Yöntemine Göre Muhasebeleştirilenler", "ÖZKAYNAK", "16.1 Ödenmiş Sermaye"])
    o = to.ozet({}, bil, None)
    assert o["defter_degeri_hisse"] == 12.0


def test_bos_satir_atlanir_ve_piyasa_degeri_evrenden():
    import pandas as pd
    from src import oranlar
    df = pd.DataFrame({"2026Q3": [None, 4e9, 30e9]},
                      index=["23.1 Grubun Karı/Zararı", "XVIII. NET DÖNEM KARI/ZARARI (XVII+XXII)", "ÖZKAYNAK"])
    assert oranlar.kalemleri_ayikla(df, "banka")["ana_net"]["2026Q3"] == 4e9
    o = dict(_o(), piyasa_degeri=None)
    o = to.kendi_hesabimizla(o, {"oran_kaynak": "hesap", "fk": 1.8, "piyasa_degeri_mn_tl": 17500.0})
    assert o["piyasa_degeri"] == 17.5e9


def test_ttm_kurulamazsa_fk_is_yatirimdan():
    import pandas as pd
    from src import oranlar
    ev = pd.DataFrame({"fk": [2.30, 5.0], "pddd": [0.6, 1.0], "piyasa_degeri_mn_tl": [17500, 1000]},
                      index=["ALBRK", "THYAO"])
    h = pd.DataFrame({"fk": [None, 4.0], "pddd": [0.58, 1.1], "son_ceyrek": ["2026Q3", "2026Q3"],
                      "fd_favok": [None, None]}, index=["ALBRK", "THYAO"])
    e = oranlar.evrene_uygula(ev, h)
    assert e.at["ALBRK", "fk"] == 2.30 and e.at["THYAO", "fk"] == 4.0 and e.at["ALBRK", "pddd"] == 0.58
    o = to.kendi_hesabimizla(dict(_o(), piyasa_degeri=17.5e9),
                             {"oran_kaynak": "hesap", "fk": 2.30, "pddd": 0.58, "ozkaynak": 30e9, "fk_isy": 2.30})
    assert o["fk_kaynagi"] == "İş Yatırım" and abs(o["hbk"] - 17.5e9 / 2.30 / 2.5e9) < 1e-9
    assert "F/K İş Yatırım'dan" in to.kontrol_notu(o)
