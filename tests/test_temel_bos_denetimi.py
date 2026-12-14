import pandas as pd

from src import temel_bos_denetimi as t


def test_grup_adi():
    b = {"ALBRK"}
    assert t.grup_adi(None, "ALBRK", b) == "banka"
    assert t.grup_adi("Sigorta", "AKGRT", b) == "sigorta"
    assert t.grup_adi("Gayrimenkul Yatırım Ortaklığı", "EKGYO", b) == "gyo"
    assert t.grup_adi("Holdingler", "KCHOL", b) == "holding"
    assert t.grup_adi("Demir Çelik", "EREGL", b) == "sanayi"


def test_bos_alanlar_ve_ornek():
    assert t.bos_alanlar({"fk": 1.0, "pddd": None}) == [a for a in t.ALANLAR if a != "fk"]
    ev = pd.DataFrame({"sektor": ["Bankacılık", "Demir Çelik", "Holdingler", "Gıda"]},
                      index=["ALBRK", "EREGL", "KCHOL", "ULKER"])
    s = t.ornek_sec(ev, {"ALBRK"}, sanayi_sayisi=1)
    assert s["ALBRK"] == "banka" and s["KCHOL"] == "holding"
    assert sum(1 for g in s.values() if g == "sanayi") == 1


def test_satir_adlari():
    df = pd.DataFrame({"a": [1, 2, 3]}, index=["XVI. ÖZKAYNAKLAR", "Nakit", "XXV. NET DÖNEM KARI/ZARARI"])
    assert "ÖZKAYNAKLAR" in t.satir_adlari(df) and "NET DÖNEM" in t.satir_adlari(df)
    assert t.satir_adlari(None) == "tablo yok"
