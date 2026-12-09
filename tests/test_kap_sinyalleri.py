from datetime import datetime, timedelta

from src import kap_sinyalleri as ks

BUGUN = datetime(2026, 12, 8)


def _b(gun_once, baslik):
    return {"tarih": BUGUN - timedelta(days=gun_once), "baslik": baslik, "url": "u"}


def test_geri_alim():
    b = [_b(5, "Payların Geri Alınmasına İlişkin Bildirim"), _b(40, "Geri Alım Programı Kapsamında İşlemler"),
         _b(120, "Payların Geri Alınmasına İlişkin Bildirim"), _b(3, "Finansal Rapor")]
    o = ks.geri_alim_ozeti(b, BUGUN)
    assert o["geri_alim_90g"] == 2 and o["geri_alim_180g"] == 3 and o["geri_alim_program"]
    assert o["geri_alim_son"] == BUGUN - timedelta(days=5)
    assert ks.geri_alim_metni(o).startswith("2 bildirim")


def test_tedbir():
    b = [_b(10, "Pay Bazında Tedbir Uygulaması (VBTS)"), _b(60, "Brüt Takas Tedbiri")]
    t = ks.tedbir_durumu(b, 30, BUGUN)
    assert t["tedbir"] and "Tedbir" in t["tedbir_baslik"]
    assert not ks.tedbir_durumu(b[1:], 30, BUGUN)["tedbir"]


def test_spk_islem_yasagi_duyurusu_tedbir_sayilmaz():
    b = [_b(3, "SPK İşlem Yasağı Nedeniyle Pay Duyurusu"), _b(5, "Özel Durum Açıklaması (Genel)")]
    assert not ks.tedbir_durumu(b, 30, BUGUN)["tedbir"]
