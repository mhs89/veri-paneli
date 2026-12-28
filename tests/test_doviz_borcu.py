"""PDF dipnotundaki döviz tablosu: yalnız kendi toplamı tutan, bugünkü döneme ait ve TL sütunu belli tablo okunur."""
import json

import pytest

from src import doviz_borcu as dv

UST = """ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ
(Tutarlar Türk Lirası’nın (“TL”) 30 Eylül 2026 tarihindeki satın alma gücü cinsinden ifade edilmiştir.)
DÖVİZ POZİSYONU TABLOSU
{donem}
{sutun}
1. Ticari alacaklar 9.000.000 100.000 80.000
2a. Parasal finansal varlıklar 1.000 10 -
4. Dönen varlıklar (1+2+3) 9.001.000 100.010 80.000
9. Toplam varlıklar (4+8) 9.001.000 100.010 80.000
"""
ALT = """10. Ticari borçlar 25.949.538 345.429 144.212
11. Finansal yükümlülükler (*) 47.329.590 670.336 260.000
12a. Parasal olan diğer yükümlülükler 25.598 469 47
12b. Parasal olmayan diğer yükümlülükler 32.320.872 735.993 63.776
13. Kısa vadeli yükümlükler (10 + 11 + 12) 105.625.598 1.752.227 468.035
14. Ticari borçlar -- -- --
15. Finansal yükümlülükler {uzun} 1.333 --
16 a. Parasal olan diğer yükümlülükler
17. Uzun vadeli yükümlülükler (14+15+16) 65.358 1.333 --
"""
TOPLAM = "18. Toplam yükümlülükler (13+17) 105.690.956 1.753.560 468.035\n"


def sayfa(donem="30 Eylül 2026", sutun="TL Karşılığı ABD Doları Avro", uzun="65.358", son=TOPLAM):
    return UST.format(donem=donem, sutun=sutun) + ALT.format(uzun=uzun) + son


def test_tablo_okunur():
    tl, neden = dv.oku(["başka sayfa", sayfa()], "2026-09-30", 1000.0, 87e9)
    assert neden == "" and tl == pytest.approx((47329590 + 65358) * 1000)
    assert dv.oku([sayfa(son="")], "2026-09-30", 1000.0, 87e9)[0] == tl           # genel toplam satırı ayrı düşmüş


def test_parantezli_eksi_yazim_ve_bos_borc():
    s = sayfa().replace("47.329.590 670.336", "(47.329.590) (670.336)").replace("25.949.538 345.429", "(25.949.538) (345.429)")
    assert dv.oku([s], "2026-09-30", 1000.0, 87e9)[0] == pytest.approx(47394948e3)


@pytest.mark.parametrize("degisim, borc, neden", [
    ({"uzun": "95.358"}, 87e9, "toplamı tutmuyor"),
    ({"donem": "31 Aralık 2025"}, 87e9, "tablo yok"),
    ({"sutun": "TL TOPLAM TL AVRO JPY"}, 87e9, "dolar sütunu yok"),         # raporunu dolarla tutan şirket (THYAO)
    ({}, 40e9, "bilançodaki borçtan büyük")])
def test_supheli_tablo_reddedilir(degisim, borc, neden):
    tl, n = dv.oku([sayfa(**degisim)], "2026-09-30", 1000.0, borc)
    assert tl is None and neden in n


def test_tl_sutunu_sonda_ise_okunmaz():
    s = UST.format(donem="30 Eylül 2026", sutun="ABD Doları Avro Diğer TL Karşılığı") + "\n".join([
        "10. Ticari borçlar 10 5 0 900", "11. Finansal yükümlülükler 20 7 0 1.500", "13. Kısa vadeli yükümlülükler 30 12 0 2.400",
        "14. Ticari borçlar - - - -", "15. Finansal yükümlülükler 5 0 0 250", "17. Uzun vadeli yükümlülükler 5 0 0 250",
        "18. Toplam yükümlülükler 35 12 0 2.650"])
    assert dv.oku([s], "2026-09-30", 1000.0, 87e9)[0] is None


def test_kayit_yalniz_ekrandaki_raporla_kullanilir(tmp_path, monkeypatch):
    d = {"hisse": {"AAA": {"no": "5", "tl": 10.0}, "BBB": {"no": "6", "tl": None}}}
    assert dv.hisse(d, "AAA", 5) == 10.0 and dv.hisse(d, "AAA", "7") is None and dv.hisse(d, "BBB", "6") is None and dv.hisse({}, "X", 1) is None
    monkeypatch.setattr(dv, "DOSYA", tmp_path / "yok.json")
    ilk = dv.kayit_oku()        # depodaki ilk tarama
    assert len(ilk["hisse"]) > 500 and dv.hisse(ilk, "TTKOM", ilk["hisse"]["TTKOM"]["no"]) > 1e11
    monkeypatch.setattr(dv, "DOSYA", tmp_path / "d.json")
    (tmp_path / "d.json").write_text(json.dumps(d))
    assert dv.kayit_oku() == d


def test_ek_baglantilari_ingilizce_rapor_haric():
    s = ('<a href=\\"https://www.kap.org.tr/tr/api/file/download/4028bb\\">ASELSAN CMB Report 30.09.2026.pdf</a>'
         '<a href=\\"https://www.kap.org.tr/tr/api/file/download/4028aa\\">ASELSAN SPK RAPORU 30.09.2026.pdf</a>')
    assert [u[-2:] for u in dv.pdf_ekleri(s)] == ["aa", "bb"]        # İngilizce adlı sona


def test_kur_denetimi_onceki_donemi_yakalar():
    kur = (49.0, 55.6)
    assert dv.kur_tutar_mi([47329590, 670336, 260000], kur)
    assert not dv.kur_tutar_mi([3187902848, 7180996, 57084761, 0], kur)                  # ISSEN, 31.12.2025 tablosu
    assert dv.kur_tutar_mi([1945021297, 14005142, 1931016155, 0], kur)                   # sütunlar TL karşılığı
    assert dv.oku([sayfa()], "2026-09-30", 1000.0, 87e9, kur)[0] is not None
    assert dv.oku([sayfa()], "2026-09-30", 1000.0, 87e9, (42.9, 50.4)) == (None, "kurla tutmuyor")
    assert dv.kur_tutar_mi([10.0, 1.0, 2.0], None)


def test_ilk_tablo_reddedilirse_sonraki_doneme_gecilmez():
    assert dv.oku([sayfa(uzun="95.358"), sayfa()], "2026-09-30", 1000.0, 87e9)[0] is None
