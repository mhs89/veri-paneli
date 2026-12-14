"""Özet'teki 'reel faiz değişirse' paneli kural tablosundan gelir."""
from src import birlesik_strateji as bs
from src.birlesik_test import DAGILIM


def test_paylar_kural_tablosundan():
    n = bs.ne_olursa(0.072)
    assert n["simdi"] == "yuksek"
    assert [s["dagilim"] for s in n["satirlar"]] == [DAGILIM["yuksek"], DAGILIM["normal"], DAGILIM["eksi"]]
    iz = n["satirlar"][2]["izleme"]
    assert abs(sum(iz.values()) - 1) < 1e-9
    assert abs(iz["doviz"] - DAGILIM["eksi"]["fon"] / 2) < 1e-9 and iz["hisse"] == DAGILIM["eksi"]["hisse"]


def test_esige_uzaklik():
    assert abs(bs.ne_olursa(0.072)["esikler"][0][1] + 0.022) < 1e-9
    n = bs.ne_olursa(0.03)
    assert n["simdi"] == "normal" and [r for r, _ in n["esikler"]] == ["yuksek", "eksi"]
    assert bs.ne_olursa(None)["esikler"] == []
