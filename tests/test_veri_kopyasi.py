import pandas as pd

from src import veri_kopyasi as vk


def test_kopya_yazar_sonra_okur(tmp_path, monkeypatch):
    monkeypatch.setenv("VERI_KOPYASI", "deneme")
    vk.KAYIT.clear()
    sayac = {"n": 0}

    def uret():
        sayac["n"] += 1
        return pd.Series([1.0, 2.0 * sayac["n"]])

    a, d1 = vk.al("x", uret, klasor=tmp_path)
    b, d2 = vk.al("x", uret, klasor=tmp_path)
    assert (d1, d2) == ("yazıldı", "okundu")
    assert sayac["n"] == 1 and a.equals(b)
    assert "deneme" in vk.satir() and "okundu" in vk.satir()


def test_kapali_her_seferinde_uretir(tmp_path, monkeypatch):
    monkeypatch.setenv("VERI_KOPYASI", "kapali")
    vk.KAYIT.clear()
    _, d = vk.al("x", lambda: 1, klasor=tmp_path)
    assert d == "kapalı" and not any(tmp_path.iterdir())
