"""Hisse dosyası: gerekçe sırası, analistin önceliği, sınırlar ve KAP listesi (ağ yok)."""
from datetime import datetime

import pytest

from src import hisse_dosyasi as hd
from src import sirket_raporu as sr

M = sr.Madde
MADDELER = [M("Kâr ve satışlar", "iyi", "2025 net kâr 2 mr TL (önceki yıl 1 mr TL)."), M("Borç durumu", "zayif", "Net borç 5 mr TL. Borç yükü yüksek."),
            M("Kârlılık", "iyi", "ROE %40. Sektör üstünde."), M("Özkaynak", "zayif", "Özkaynak eksi.")]
ORANLAR = [M("F/K", "zayif", "F/K 20,5, sektör ortalaması 10,0. Sektöre göre %100 daha pahalı."), M("PD/DD", "iyi", "PD/DD 0,8, sektör ortalaması 1,2.")]


def g(konu, kisa="k", uzun="u"):
    return {"konu": konu, "kisa": kisa, "uzun": uzun}


def analiz(arti=(), eksi=(), durum="tamam", **olculer):
    return {"durum": durum, "arti": list(arti), "eksi": list(eksi), "olculer": olculer}


def test_analist_yoksa_rapor_maddeleri_kullanilir():
    a, e = hd.adaylar(MADDELER, ORANLAR)
    assert [x["konu"] for x in a] == ["kar", "roe", "deger"] and [x["konu"] for x in e] == ["borc", "ozkaynak", "deger"]
    assert a[0]["kisa"] == "yıllık net kârı artıyor" and e[2] == {"konu": "deger", "kisa": "F/K sektörüne göre yüksek", "uzun": "F/K 20,5, sektör ortalaması 10,0"}


def test_analist_kendi_konularinda_eski_maddelerin_yerine_gecer():
    a, e = hd.adaylar(MADDELER, ORANLAR, analiz([g("ana_is", "ana iş kârı artıyor")], [g("nakit", "nakit yok"), g("roe", "roe düşük")]))
    assert [x["konu"] for x in a] == ["ana_is", "deger"]          # eski kâr maddesi yok, 'Kârlılık iyi' analistin tersini söylemez
    assert [x["konu"] for x in e] == ["nakit", "roe", "ozkaynak", "deger"]


def test_analistin_olctugu_ozkaynak_karliligi_eski_maddeden_gelmez():
    assert "roe" not in [x["konu"] for x in hd.adaylar(MADDELER, [], analiz(roe=0.27, enflasyon=0.30))[0]]


def test_almama_sirasi_tedbir_eleme_bicak_uyari():
    _, e = hd.adaylar([], [], analiz(eksi=[g("borc")]), "Düşük hacim", ["Değer tuzağı riski: x.", "Kırmızı bayrak: Marj kırılması (y)"],
                      "Açığa satış yasağı", True)
    assert [x["kisa"] for x in e] == ["borsa tedbiri (VBTS) var: Açığa satış yasağı", "düşük hacim",
                                      "düşen bıçak: fiyatı ve kârı birlikte geriliyor", "değer tuzağı riski: x", "marj kırılması", "k"]
    assert hd.adaylar([], [], tedbir="")[1][0]["kisa"] == "borsa tedbiri (VBTS) var" and hd.adaylar([], []) == ([], [])


def test_analist_varken_nakit_uyarisi_yinelenmez():
    u = ["Kırmızı bayrak: Kâr nakde dönmüyor (az)", "Skor eksik veriyle."]
    assert [x["konu"] for x in hd.adaylar([], [], analiz(eksi=[g("nakit")]), uyarilar=u)[1]] == ["uyari1", "nakit"]
    assert hd.adaylar([], [], None, uyarilar=u)[1][0]["kisa"] == "kâr nakde dönmüyor"


def test_pay_geri_alimi_alma_yaninda():
    a, _ = hd.adaylar(MADDELER, ORANLAR, geri_alim="son 90 günde 2 bildirim")
    assert [x["konu"] for x in a] == ["kar", "roe", "geri_alim", "deger"]


def test_en_cok_uc_gerekce_ve_fiyata_yer():
    l = [g(k) for k in ("kar", "borc", "nakit", "roe", "deger")]
    assert [x["konu"] for x in hd.sec(l)] == ["kar", "borc", "deger"] and hd.sec(l)[0] is l[0]
    assert [x["konu"] for x in hd.sec(l[:4])] == ["kar", "borc", "nakit"]


def _s(*a, **k):
    return [(x["yon"], x["olcu"], x["simdi"], x["sinir"]) for x in hd.sinirlar(*a, **k)]


def test_borc_siniri_iki_yonde():
    assert _s(analiz(net_borc=1e9, borc_favok=1.24)) == [("zayiflatir", "Net borç/FAVÖK", "1,2", "3,0 üstüne çıkarsa")]
    assert _s(analiz(net_borc=1e9, borc_favok=4.5)) == [("guclendirir", "Net borç/FAVÖK", "4,5", "3,0 altına inerse")]
    assert _s(analiz(net_borc=-2e9)) == [("zayiflatir", "Net nakit", "2,0 mr", "biterse")]


@pytest.mark.parametrize("m, m0, beklenen", [
    (0.12, 0.10, ("zayiflatir", "%12,0", "%10,0 altına inerse")), (0.04, -0.02, ("zayiflatir", "%4,0", "eksiye dönerse")),
    (0.08, 0.10, ("guclendirir", "%8,0", "%10,0 üstüne çıkarsa")), (-0.03, 0.05, ("guclendirir", "−%3,0", "artıya geçerse"))])
def test_marj_siniri(m, m0, beklenen):
    (yon, olcu, simdi, sinir), = _s(analiz(marj=m, marj0=m0))
    assert (yon, simdi, sinir) == beklenen and olcu == "Ana iş kâr marjı"


def test_banka_siniri_enflasyon_ve_nakit_siniri():
    assert _s(analiz(roe=0.4, enflasyon=0.3)) == [("zayiflatir", "Özkaynak kârlılığı", "%40", "enflasyonun (%30) altına inerse")]
    assert _s(analiz(roe=0.2, enflasyon=0.3))[0][0] == "guclendirir"
    assert _s(analiz(nakit_orani=1.2)) == [("zayiflatir", "Kasaya giren / net kâr", "%120", "%80 altına inerse")]
    assert _s(analiz(nakit_orani=-0.5))[0][2:] == ("eksi", "%80 üstüne çıkarsa")


def test_sinir_en_cok_uc_ve_sonuncusu_fiyat():
    s = _s(analiz(net_borc=1e9, borc_favok=2, marj=0.1, marj0=0.08, nakit_orani=1.0), {"alt": 5.0, "ust": 8.0}, 6.0)
    assert len(s) == 3 and s[2] == ("zayiflatir", "Fiyat (TL)", "6,00", "8,00 üstüne çıkarsa")
    assert _s(analiz(), {"alt": 5.0, "ust": 8.0}, 9.0) == [("guclendirir", "Fiyat (TL)", "9,00", "8,00 altına inerse")]
    assert hd.sinirlar(None) == [] and hd.sinirlar(analiz(durum="eski", borc_favok=2, net_borc=1)) == []


def test_kap_oku_yeni_rapor_yoksa_indirmez_kap_kapaliysa_son_kayit(monkeypatch):
    from src import kap_anlasma, kap_bilanco, kap_sinyalleri

    monkeypatch.setattr(kap_anlasma.time, "sleep", lambda s: None)
    liste = [{"tarih": datetime(2026, 11, 5), "baslik": "Finansal Rapor", "url": "https://www.kap.org.tr/tr/Bildirim/100001"}]
    monkeypatch.setattr(kap_sinyalleri, "bildirimler", lambda kod, limit=100: list(liste))
    n = []
    monkeypatch.setattr(kap_bilanco, "topla", lambda l, oku: n.append(1) or {"no": "x", "son": {"a": len(n)}})
    d = hd.kap_oku("AAA")
    assert d["ilk"] == "100001" and len(n) == 1
    d2 = hd.kap_oku("AAA", d)
    assert len(n) == 1 and d2["k"] is d["k"] and d2["zaman"] >= d["zaman"]       # yeni rapor yok: indirilmedi
    liste.insert(0, liste[0] | {"tarih": datetime(2027, 2, 20), "url": "https://www.kap.org.tr/tr/Bildirim/100002"})
    assert hd.kap_oku("AAA", d)["k"]["son"] == {"a": 2}                            # yeni rapor çıktı: okundu
    liste.clear()
    assert hd.kap_oku("AAA", d) is d
    with pytest.raises(RuntimeError):
        hd.kap_oku("AAA")


def test_ozkaynagi_eksi_sirket_almamada_once_gelir():
    bil = [sr.Madde("Borç durumu", "zayif", "Net borç FAVÖK'ün 3,7 katı."), sr.Madde("Özkaynak", "zayif", "Özkaynak varlıkların -%2'si.")]
    pddd = sr.Madde("PD/DD", "zayif", "Özkaynağı eksi. PD/DD anlamsız.")
    alma, almama = hd.adaylar(bil, [pddd], elendi="Düşük likidite")
    assert almama[0]["kisa"].startswith("özkaynağı eksi")
    assert [g["konu"] for g in almama].count("ozkaynak") == 1 and not alma
