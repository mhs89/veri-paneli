from datetime import date

import pandas as pd

from src import birlesik_strateji as bs


def _kayit(tarih, mod="birlesik"):
    return {"tarih": tarih, "mod": mod, "dagilim": {"hisse": 0.6, "altin": 0.2, "fon": 0.2},
            "hisseler": [{"kod": "A", "fiyat": 10.0}, {"kod": "B", "fiyat": 20.0}],
            "fiyatlar": {"BIST100": 100.0, "altin": 1000.0, "fon": 1.0}}


def test_dengeleme_takvimi():
    assert bs.dengeleme_gerekli(date(2026, 12, 8), None)
    k = _kayit("2026-12-08")
    assert not bs.dengeleme_gerekli(date(2026, 12, 15), k)
    assert bs.dengeleme_gerekli(date(2027, 1, 4), k)
    assert not bs.dengeleme_gerekli(date(2027, 2, 1), _kayit("2027-01-04"))
    assert bs.dengeleme_gerekli(date(2027, 7, 5), _kayit("2027-01-04"))


def test_donem_getirisi_ve_cikis_kurali():
    k = _kayit("2027-01-04")
    fiyat = {"A": 11.0, "B": 22.0, "BIST100": 130.0, "altin": 1000.0, "fon": 1.0}
    g = bs.donem_getirisi(k, fiyat)
    assert abs(g["strateji"] - 0.06) < 1e-9          # %60 × %10
    assert abs(g["sabit"] - 0.18) < 1e-9             # %60 × %30
    deger = bs.toplam_deger([k], fiyat)
    mod, neden = bs.mod_sec(date(2027, 7, 5), [k], deger)
    assert mod == "sabit" and "Temmuz" in neden
    assert bs.mod_sec(date(2027, 1, 4), [k], deger)[0] == "birlesik"   # yalnızca Temmuz'da bakılır
    assert bs.mod_sec(date(2028, 1, 3), [_kayit("2027-07-05", "sabit")], deger)[0] == "sabit"


def test_portfoy_birlesik_uygula():
    from src.portfoy import _birlesik_uygula
    h = _kayit("2027-01-04")
    r = {"kod": "C", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 1, 6))
    assert r["oneri"] == "ÇIK" and r["birlesik_listede"] is False
    r = {"kod": "C", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 3, 1))
    assert r["oneri"] == "TUT" and r["uyarilar"]
    r = {"kod": "A", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 1, 6))
    assert "listesinde" in r["gerekce"]


def test_rapor_metni():
    m = bs.rapor({**_kayit("2026-12-08"), "reel_faiz": 0.06}, {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0},
                 date(2026, 12, 8), "")
    assert "Ocak 2027" in m and "%60 hisse" in m
