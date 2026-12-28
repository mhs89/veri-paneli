"""Şirket sözünü tuttu mu (src/sirket_hedefi.py, config/sirket_hedefi.yaml)."""
import re
from datetime import date

import pytest

from src import sirket_hedefi as sh

KAYIT = sh.oku()
SATIR = [(k, x) for k, l in KAYIT["hisse"].items() for x in l]


@pytest.mark.parametrize("h, v, beklenen", [
    ({"alt": 5, "ust": 7}, 5.0, sh.TUTTU), ({"alt": 5, "ust": 7}, 7.4, sh.ASTI),
    ({"alt": 5, "ust": 7}, 4.9, sh.GERIDE), ({"alt": 34, "ust": 36}, 33, sh.GERIDE), ({"alt": 4.5, "ust": 5.5}, 6.0, sh.ASTI),
    ({"alt": 10}, 4.1, sh.GERIDE), ({"alt": 10}, 13.1, sh.TUTTU),
    ({"yaklasik": 30}, 29.4, sh.TUTTU), ({"yaklasik": 826}, 755, sh.SINIRDA), ({"yaklasik": 940}, 824, sh.GERIDE), ({"yaklasik": 4}, -0.6, sh.GERIDE),
    ({"kelime": "orta tek haneli"}, 8.0, sh.ASTI), ({"kelime": "orta tek haneli"}, 6.5, sh.SINIRDA), ({"kelime": "orta tek haneli"}, -2.2, sh.GERIDE),
    ({"kelime": "orta yirmili"}, 21.4, sh.GERIDE), ({"kelime": ["düşük tek haneli daralma", "yatay"]}, -2.7, sh.TUTTU),
])
def test_hukum(h, v, beklenen):
    assert sh.hukum(h, v) == beklenen


def test_yon():
    a = {"alt": 5, "ust": 7}
    assert sh.yon(a, {"alt": 4, "ust": 5}) == -1 and sh.yon(a, {"alt": 6, "ust": 9}) == 1 and sh.yon(a, dict(a)) == 0
    assert sh.yon(a, {"alt": 4, "ust": 8}) == 0                                  # aralık genişledi: yönü yok
    assert sh.yon({"kelime": "düşük tek haneli"}, {"kelime": "düşük tek haneli daralma"}) == -1
    assert sh.yon({"alt": 65, "ust": 75}, {"alt": 60}) == -1 and sh.yon({"yaklasik": 5}, {"alt": 3, "ust": 3.5}) == -1


# ------------------------------------------------ elle doldurulan kayıt: yazım hatası sayfaya çıkmasın

def _sayilar(s: str) -> list[float]:
    return [float(x.replace(".", "").replace(",", ".")) for x in re.findall(r"\d[\d.]*(?:,\d+)?", s)]


@pytest.mark.parametrize("kod, x", SATIR, ids=[f"{k}-{x['yil']}-{x['kalem']}" for k, x in SATIR])
def test_kayit_tutarli(kod, x):
    assert re.fullmatch(r"[A-Z]{4,6}", kod) and 2024 <= x["yil"] <= 2030 and x["hedef"]
    tarih = [str(h["tarih"]) for h in x["hedef"]]
    assert tarih == sorted(tarih) and all(date.fromisoformat(t) for t in tarih)
    for h in x["hedef"]:
        assert isinstance(h["kap"], int) and 1_100_000 < h["kap"] < 3_000_000 and h["yazi"]
        sayi = _sayilar(str(h["yazi"]))
        if "kelime" in h:                                                        # sözle verilen: bilinen aralık adı, yazıda rakam yok
            for k in h["kelime"] if isinstance(h["kelime"], list) else [h["kelime"]]:
                assert k in sh.KELIME
            assert not sayi
        elif "±" in str(h["yazi"]):
            assert (h["alt"], h["ust"]) == pytest.approx((sayi[0] - sayi[1], sayi[0] + sayi[1]))
        elif "yaklasik" in h:
            assert len(sayi) == 1 and abs(sayi[0] - h["yaklasik"]) < .1
        elif "ust" in h:
            assert [h["alt"], h["ust"]] == pytest.approx(sayi) and h["alt"] < h["ust"]
        elif "alt" in h:
            assert [h["alt"]] == pytest.approx(sayi) and ("üstü" in h["yazi"] or "en az" in h["yazi"])
        else:
            assert x.get("kiyassiz")                                             # rakama çevrilemeyen hedef hükme girmez
    r = x.get("sonuc")
    if r and "deger" in r:
        assert isinstance(r["kap"], int)
        if "yazi" in r:
            assert abs(_sayilar(str(r["yazi"]))[0] - abs(r["deger"])) < .5
        assert "(" not in x["kalem"] or "yazi" in r                              # birimli kalem yüzde gibi yazılmaz
    elif r:
        assert r == {"yazi": "bulunamadı"}
    else:
        assert x["yil"] >= date.fromisoformat(KAYIT["tarih"]).year               # geçmiş yılın sonucu ya yazılır ya "bulunamadı"
    assert x.get("oto") in (None, "satis")


def test_kayit_sade():
    from collections import Counter
    assert len(KAYIT["hisse"]) >= 38
    assert max(Counter((k, x["yil"]) for k, x in SATIR).values()) <= 3
    assert max(Counter((k, x["yil"], x["kalem"]) for k, x in SATIR).values()) == 1


# ------------------------------------------------ hesap

def _kayit(*satir):
    return {"tarih": "2026-12-28", "hisse": {"AAA": list(satir)}}


def _s(yil, kalem, hedef, sonuc=None, **ek):
    return {"yil": yil, "kalem": kalem, "hedef": [{"tarih": f"{yil}-02-01", "kap": 1500000, "yazi": "x", **h} for h in hedef],
            **({"sonuc": sonuc} if sonuc else {}), **ek}


BUGUN = date(2026, 12, 28)


def test_ilk_hedefle_kiyaslanir():
    """Yıl içinde 6-7'den 3-4'e düşürülen hedefi tutturmak söz tutmak değildir."""
    s = sh.hesapla("AAA", _kayit(_s(2025, "FAVÖK marjı", [{"alt": 6, "ust": 7}, {"alt": 3, "ust": 4}], {"deger": 3.5, "kap": 1})), bugun=BUGUN)
    assert s["gecmis"][0]["hukum"] == sh.GERIDE and s["gecmis"][0]["yon"] == -1


def test_hedefi_olmayan_hisse_yer_tutmaz():
    assert sh.hesapla("YOKK", KAYIT) is None


def test_yargi():
    tam = _s(2025, "Satış büyümesi", [{"alt": 5, "ust": 7}], {"deger": 6, "kap": 1})
    kotu = _s(2025, "FAVÖK marjı", [{"alt": 6}], {"deger": 3.5, "kap": 1})
    inen = _s(2024, "FAVÖK marjı", [{"alt": 6}, {"alt": 4}], {"yazi": "bulunamadı"})
    y = lambda *a: sh.yargi(sh.hesapla("AAA", _kayit(*a), bugun=BUGUN))
    assert y(tam)[0] == "Hüküm için erken."
    assert y(tam, {**tam, "yil": 2024}) == ("Sözünü tuttu.", "artis", "2024 ve 2025 için ilk açıkladığı 2 hedefin hepsi tuttu.")
    assert y(tam, kotu)[:2] == ("Karışık.", "uyarirenk")
    assert y(tam, kotu, {**kotu, "yil": 2024})[0] == "Sık sık geride kaldı."
    ad, _, cumle = y(tam, {**tam, "yil": 2024}, inen)                            # sonucu bulunamayan düşürülmüş hedef gizlenmez
    assert ad == "Karışık." and cumle.endswith("2024 FAVÖK marjı hedefini yıl içinde düşürdü, sonucu bulunamadı.")
    assert y(tam, {**kotu, "kiyassiz": True})[0] == "Hüküm için erken."
    assert y(tam, _s(2026, "FAVÖK marjı", [{"alt": 6}, {"alt": 4}]))[2].endswith("2026 hedefini yıl içinde düşürdü.")


def test_yil_ici_degisim_cumlesi():
    a, b = [{"alt": 6}, {"alt": 4}], [{"alt": 6}]
    d = lambda *l: sh._degisim(sh.hesapla("AAA", _kayit(*(_s(2026, k, h) for k, h in l)), bugun=BUGUN)["simdi"])
    assert d(("FAVÖK marjı", a), ("Satış büyümesi", a)) == " 2026 hedefini yıl içinde düşürdü."
    assert d(("İhracat (bin adet)", a), ("Üretim (bin adet)", b)) == " 2026 ihracat hedefini yıl içinde düşürdü."
    assert d(("A", a), ("B", a), ("C", b)) == " 2026 için 3 hedefinden 2'sini yıl içinde düşürdü."
    assert d(("A", b)) == ""


def test_yil_donumunde_iki_yilin_hedefi_karismaz():
    s = sh.hesapla("AAA", _kayit(_s(2026, "FAVÖK marjı", [{"alt": 6}, {"alt": 4}]), _s(2027, "FAVÖK marjı", [{"alt": 5}])), bugun=date(2027, 2, 20))
    y = sh.yazi(s)
    assert y["yil"] == 2027 and [x[0] for x in y["simdi"]] == ["FAVÖK marjı", "FAVÖK marjı, 2026"] and "düşürdü" not in y["ek"]


def _rapor(bitis, ay, a, b):
    return {"nitelik": "Konsolide", "bitis": bitis, "ay": ay, "kum": {"satis": a}, "kum0": {"satis": b}}


def test_satis_raporundan():
    x = _s(2026, "Satış büyümesi", [{"alt": 4, "ust": 6}], oto="satis")
    g = sh.hesapla("AAA", _kayit(x), dosya={"son": _rapor("2026-09-30", 9, 104.1, 100)}, bugun=BUGUN)
    assert g["simdi"][0]["gidis"] == (4.1, 9) and sh.yazi(g)["gidis"] == ["İlk 9 ayda satış büyümesi: +%4,1."]
    y = sh.hesapla("AAA", _kayit(x), dosya={"son": _rapor("2027-03-31", 3, 1, 1), "yil": _rapor("2026-12-31", 12, 103.2, 100)}, bugun=date(2027, 5, 1))
    assert y["gecmis"][0]["sonuc"]["deger"] == 3.2 and y["gecmis"][0]["hukum"] == sh.GERIDE      # yıl sonu bilançosu gelince kendiliğinden
    eski = sh.hesapla("AAA", _kayit(x), dosya={"son": _rapor("2025-12-31", 12, 130, 100)}, bugun=BUGUN)
    assert eski["simdi"][0]["gidis"] is None                                      # geçen yılın rakamı bu yılınki sanılmaz
    ocak = _s(2026, "Satış büyümesi", [{"alt": 4, "ust": 6}], oto="satis", bitis="2027-01-31")
    assert sh.hesapla("AAA", _kayit(ocak), dosya={"son": _rapor("2026-10-31", 9, 97.3, 100)}, bugun=BUGUN)["simdi"][0]["gidis"] == (-2.7, 9)


def test_ekran_yazisi():
    s = sh.hesapla("AAA", _kayit(_s(2025, "FAVÖK marjı", [{"alt": 6, "ust": 7, "yazi": "%6-7"}, {"alt": 3, "ust": 4, "yazi": "%3-4"}], {"deger": 4, "kap": 7}, taban="T."),
                                 _s(2025, "Satış büyümesi", [{"alt": 6, "yazi": "%6 üstü"}], {"deger": -2.2, "kap": 8}, taban="T.")), bugun=BUGUN)
    y = sh.yazi(s)
    assert y["gecmis"][0] == ["2025", "FAVÖK marjı", "%6-7<br><small>sonra %3-4</small>", "%4", "dusus", "geride"]
    assert y["gecmis"][1][3] == "−%2,2" and y["taban"] == ["T."] and set(y["kaynak"]) == {1500000, 7, 8}


# ------------------------------------------------ günlük iş

def test_gunluk_is_yalniz_yeniyi_okur():
    liste = [{"disclosureIndex": 5, "subject": sh.KONU, "stockCodes": "AAA, BBB", "publishDate": "05.01.2027 18:10:00"},
             {"disclosureIndex": 6, "subject": "Kar Payı", "stockCodes": "AAA", "publishDate": "05.01.2027 18:10:00"},
             {"disclosureIndex": 4, "subject": sh.KONU, "stockCodes": "CCC", "publishDate": "04.01.2027 18:10:00"}]
    eski = {"kayit": {"CCC": [{"no": "4", "tarih": "2027-01-04", "cumleler": ["x"]}]}}
    istenen = []
    metin = "2027 yılında satış gelirlerimizin %10 ile %15 arasında büyümesini bekliyoruz. Toplantımız Ankara'da yapılmıştır."
    d = sh.guncelle(eski, date(2026, 12, 29), date(2027, 1, 5), lambda a, b: liste, lambda no: istenen.append(no) or metin)
    assert istenen == ["5"] and set(d["kayit"]) == {"AAA", "BBB", "CCC"} and d["tarih"] == "2027-01-05"
    assert d["kayit"]["AAA"][0]["cumleler"] == ["2027 yılında satış gelirlerimizin %10 ile %15 arasında büyümesini bekliyoruz."]
    s = sh.hesapla("BBB", {"tarih": "2026-12-28", "hisse": {}}, d)                # kayıtta olmayan hissede de şirketin cümlesi görünür
    assert s["yeni"][0]["no"] == "5" and sh.yargi(s) == ("", "", "")


def test_okunamayan_bildirim_yeniden_denenir():
    def bozuk(no):
        raise OSError
    x = [{"disclosureIndex": 5, "subject": sh.KONU, "stockCodes": "AAA", "publishDate": "05.01.2027"}]
    d = sh.guncelle({}, date(2027, 1, 1), date(2027, 1, 5), lambda a, b: x, bozuk)
    assert d["kayit"]["AAA"][0]["okunamadi"]
    d = sh.guncelle(d, date(2027, 1, 1), date(2027, 1, 6), lambda a, b: x, lambda no: "FAVÖK marjımızın %12 olmasını hedefliyoruz.")
    assert d["kayit"]["AAA"][0]["cumleler"] and "okunamadi" not in d["kayit"]["AAA"][0]


def test_cumle_kap_artigi_temizlenir():
    assert sh.cumleler(r"Net rafineri marjı beklentimiz • \t 20-22 dolar, üretim %95 seviyesindedir.") == [
        "Net rafineri marjı beklentimiz • 20-22 dolar, üretim %95 seviyesindedir."]
