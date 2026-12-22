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
    _, e = hd.adaylar([], [], analiz(eksi=[g("borc")]), {"alt": 5, "ust": 8}, 10, "düşük hacim", ["Kâr şişkin olabilir."], True, True)
    assert [x["konu"] for x in e] == ["tedbir", "on_eleme", "bicak", "uyari", "borc", "fiyat"]
    assert e[3]["kisa"] == "kâr şişkin olabilir" and e[5]["uzun"] == "Fiyat 10,0 TL, adil aralığın üstü 8,00 TL"


def test_analist_varken_nakit_uyarisi_yinelenmez():
    u = ["Kırmızı bayrak: Kâr nakde dönmüyor.", "Skor eksik veriyle."]
    assert [x["konu"] for x in hd.adaylar([], [], analiz(eksi=[g("nakit")]), uyarilar=u)[1]] == ["uyari", "nakit"]
    assert hd.adaylar([], [], analiz(eksi=[g("nakit")]), uyarilar=u[:1])[1] == [g("nakit")]
    assert hd.adaylar([], [], None, uyarilar=["Kırmızı bayrak: Kâr nakde dönmüyor (faaliyet nakit akışı az)"])[1][0] == {
        "konu": "uyari", "kisa": "kâr nakde dönmüyor", "uzun": "Kırmızı bayrak: Kâr nakde dönmüyor (faaliyet nakit akışı az)"}


def test_fiyat_adil_araligin_altindaysa_alma_yanindadir():
    a, e = hd.adaylar([], [], None, {"alt": 12.0, "ust": 15.0}, 10.0)
    assert [x["konu"] for x in a] == ["fiyat"] and e == []
    assert hd.adaylar([], [], None, {"alt": 9.0, "ust": 15.0}, 10.0) == ([], []) == hd.adaylar([], [], None, None, None)


def test_en_cok_uc_gerekce_ve_fiyata_yer():
    l = [g(k) for k in ("kar", "borc", "nakit", "roe", "fiyat")]
    assert [x["konu"] for x in hd.sec(l)] == ["kar", "borc", "fiyat"] and hd.sec(l)[0] is l[0]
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


def test_kap_satirlari_rutin_haric_en_yeni_once():
    def b(gun, baslik, url="https://www.kap.org.tr/tr/Bildirim/1"):
        return {"tarih": datetime(2026, 12, gun), "baslik": baslik, "url": url}
    l = [b(1, "Yeni İş İlişkisi"), b(9, "SPK İşlem Yasağı Bulunan Yatırımcılar"), b(8, "Pay Bazında Devre Kesici Bildirimi"),
         b(8, "BIST Pay Endeksleri"), b(8, "BISTECH Pay Piyasası Alım Satım Sistemi Duyurusu"), b(8, "VİOP İşlem İptali Duyuruları"),
         b(7, "Finansal Rapor"), b(5, "Kar Payı Dağıtım İşlemlerine İlişkin Bildirim", "javascript:alert(1)")]
    s = hd.kap_satirlari(l)
    assert [x["tur"] for x in s] == ["Finansal rapor", "Temettü / sermaye", "Yeni iş ilişkisi"]
    assert s[1]["url"] == "" and s[0]["url"].startswith("https://") and len(hd.kap_satirlari(l * 5)) == hd.KAP_ADET
    assert hd.kap_satirlari([]) == []


def test_kap_oku_yeni_rapor_yoksa_indirmez_kap_kapaliysa_son_kayit(monkeypatch):
    from src import kap_anlasma, kap_bilanco, kap_sinyalleri

    monkeypatch.setattr(kap_anlasma.time, "sleep", lambda s: None)
    liste = [{"tarih": datetime(2026, 11, 5), "baslik": "Finansal Rapor", "url": "https://www.kap.org.tr/tr/Bildirim/100001"}]
    monkeypatch.setattr(kap_sinyalleri, "bildirimler", lambda kod, limit=100: list(liste))
    n = []
    monkeypatch.setattr(kap_bilanco, "topla", lambda l, oku: n.append(1) or {"no": "x", "son": {"a": len(n)}})
    d = hd.kap_oku("AAA")
    assert d["ilk"] == "100001" and len(d["kap"]) == 1 and len(n) == 1
    d2 = hd.kap_oku("AAA", d)
    assert len(n) == 1 and d2["k"] is d["k"] and d2["zaman"] >= d["zaman"]       # yeni rapor yok: indirilmedi
    liste.insert(0, liste[0] | {"tarih": datetime(2027, 2, 20), "url": "https://www.kap.org.tr/tr/Bildirim/100002"})
    assert hd.kap_oku("AAA", d)["k"]["son"] == {"a": 2}                            # yeni rapor çıktı: okundu
    liste.clear()
    assert hd.kap_oku("AAA", d) is d
    with pytest.raises(RuntimeError):
        hd.kap_oku("AAA")
