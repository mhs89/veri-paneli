from datetime import datetime

import pytest

from src.kurum_tahmin import oneri_grubu, tahmin_ozeti


@pytest.mark.parametrize("metin, grup", [
    ("AL", "AL"), ("Al", "AL"), ("Endeksin Üzerinde", "AL"), ("Güçlü Al", "AL"), ("Outperform", "AL"),
    ("SAT", "SAT"), ("Endeksin Altında", "SAT"), ("Underperform", "SAT"),
    ("TUT", "TUT"), ("Nötr", "TUT"), ("Endekse Paralel", "TUT"), ("Hold", "TUT"),
    ("", "–"), (None, "–"), ("Değerlendirme dışı", "–"),
])
def test_oneri_grubu(metin, grup):
    assert oneri_grubu(metin) == grup


def test_tahmin_ozeti_son_3_ay_ve_potansiyel():
    bugun = datetime(2026, 12, 8)
    raporlar = [
        {"kurum": "A", "tarih": "01.12.2026", "oneri": "AL", "hedef": 400.0},
        {"kurum": "B", "tarih": "15.11.2026", "oneri": "Endeksin Altında", "hedef": 300.0},
        {"kurum": "C", "tarih": "01.03.2026", "oneri": "AL", "hedef": 999.0},   # 3 aydan eski: dışarıda
        {"kurum": "D", "tarih": "20.10.2026", "oneri": "Nötr", "hedef": None},  # hedef yok: dışarıda
    ]
    o = tahmin_ozeti(raporlar, fiyat=320.0, bugun=bugun)
    assert o["n"] == 2 and not o["tum_donem"]
    assert o["ort"] == 350.0 and o["en_yuksek"] == 400.0 and o["en_dusuk"] == 300.0
    assert [x["kurum"] for x in o["satirlar"]] == ["A", "B"]  # yeniden eskiye
    assert o["satirlar"][0]["potansiyel"] == pytest.approx(0.25)
    assert o["sayac"] == {"AL": 1, "TUT": 0, "SAT": 1}


def test_son_3_ayda_rapor_yoksa_tumunu_kullanir():
    o = tahmin_ozeti([{"kurum": "C", "tarih": "01.03.2026", "oneri": "AL", "hedef": 500.0}], fiyat=None,
                     bugun=datetime(2026, 12, 8))
    assert o["tum_donem"] and o["n"] == 1 and o["satirlar"][0]["potansiyel"] is None
