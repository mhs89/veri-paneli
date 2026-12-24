"""Hisseye giriş işaretleri (src/giris_isaretleri.py)."""
from datetime import date

import pandas as pd
import pytest

from src import giris_isaretleri as g


def _s(**k):
    return pd.Series({pd.Timestamp(a.replace("_", "-")[1:]): v for a, v in k.items()}, dtype=float)


TUFE = _s(_2026_10_01=.2977, _2026_11_01=.3008, _2026_12_01=.295, _2027_01_01=.29, _2027_02_01=.285)
FAIZ = _s(_2026_01_23=.37, _2026_10_23=.36)


def test_bugun_ucu_de_gelmedi_ve_degerler():
    d = g.hesapla(FAIZ, _s(_2026_12_18=.39), TUFE, date(2026, 12, 23))
    assert [x["geldi"] for x in d["isaretler"]] == [False] * 3 and d["indirim"] == 0     # Ekim indirimi plandan önce, sayılmaz
    assert d["reel"] == pytest.approx(.0592) and d["tufe_onceki"] == pytest.approx(.2977)  # Aralık enflasyonu henüz bilinmiyor
    assert g.oneri(d)[0] == "Para KTV'de kalsın, sepeti alma"


def test_ilk_indirim_tek_basina_yetmez_fonlama_da_donmeli():
    faiz = pd.concat([FAIZ, _s(_2027_01_22=.35)])
    d = g.hesapla(faiz, _s(_2026_12_18=.39), TUFE, date(2027, 1, 25))
    assert d["indirim"] == 1 and not d["isaretler"][0]["geldi"]
    d = g.hesapla(faiz, _s(_2026_12_18=.39, _2027_01_29=.35), TUFE, date(2027, 2, 1))
    assert d["isaretler"][0]["geldi"] and d["isaretler"][0]["tarih"] == date(2027, 1, 29)
    assert g.oneri(d) [0] == "1 giriş işareti geldi" and "dörtte biri BIST 30 fonuna" in g.oneri(d)[1]


def test_ikinci_indirim_ve_reel_faiz_esigi():
    faiz = pd.concat([FAIZ, _s(_2027_01_22=.35, _2027_03_19=.33)])
    d = g.hesapla(faiz, _s(_2026_12_18=.35), TUFE, date(2027, 3, 20))
    assert [x["geldi"] for x in d["isaretler"]] == [True, True, True]
    assert d["isaretler"][2]["tarih"] == date(2027, 3, 19) and "tamamı" in g.oneri(d)[1]   # %33 - %28,5 = 4,5 puan


def test_gelen_isaret_kalir_kosul_bozulunca_soylenir():
    faiz = pd.concat([FAIZ, _s(_2027_01_22=.35)])
    d = g.hesapla(faiz, _s(_2027_01_29=.35, _2027_02_05=.40), TUFE, date(2027, 2, 6))
    assert d["isaretler"][0]["geldi"] and d["isaretler"][0]["simdi"] is False


def test_esikte_tam_bes_puan_inmis_sayilmaz():
    d = g.hesapla(_s(_2026_10_23=.35), None, _s(_2026_11_01=.30), date(2026, 12, 23))
    assert d["reel"] == pytest.approx(.05) and d["isaretler"][2]["geldi"] is False      # kural da %5'i yüksek sayar


def test_veri_yoksa_gelmedi_denmez():
    d = g.hesapla(None, None, TUFE, date(2026, 12, 23))
    assert [x["geldi"] for x in d["isaretler"]] == [None] * 3 and d["reel"] is None
    assert g.oneri(None)[0].startswith("Para KTV")


def test_indirim_yazisi_sayimin_baslangicini_soyler_ekimi_yok_saymaz():
    assert g.indirim_yazisi(0) == "22.12.2026'dan beri indirim yok (son indirim 22.10.2026)"
    assert g.indirim_yazisi(1) == "22.12.2026'dan beri 1 indirim"
    assert g.indirim_yazisi(None) == "İndirim sayısı bilinmiyor"
    assert g.ONCEKI_INDIRIM < g.BASLANGIC
