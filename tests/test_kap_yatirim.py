"""Şirketin KAP'ta açıkladığı yatırım takvimi: yalnız kendi yatırımının ileri tarihli cümlesi, aynen."""
from datetime import date

import pytest

from src import kap_yatirim as ky

BUGUN = date(2026, 12, 28)


@pytest.mark.parametrize("metin, hedef", [
    ("Afyon Karahisar depolamalı rüzgar enerjisi santrali projesinin Ekim 2027'de devreye alınması planlanmaktadır.", "2027-11-01"),
    ("Üretim tesisinin tamamlanarak 2027 yılının ilk çeyreğinde üretime başlaması planlanmaktadır.", "2027-04-01"),
    ("Tesisin 2027 yılının ilk yarısı itibarıyla faaliyete geçirilmesi hedeflenmektedir.", "2027-07-01"),
    ("Santrallerin 2028 yılı içerisinde devreye alınması planlanmaktadır.", "2029-01-01"),
    ("Fabrika yatırımının 30.06.2027 tarihinde tamamlanması öngörülmektedir.", "2027-07-01")])
def test_tarih_veren_cumle(metin, hedef):
    assert ky.takvim("Şirketimiz yatırımına devam etmektedir. " + metin + " Kamuoyuna saygıyla duyurulur.", BUGUN) == [{"cumle": metin, "hedef": hedef}]


@pytest.mark.parametrize("metin", [
    "Üretim tesisimiz 01.09.2026 tarihi itibarıyla devreye alınarak üretime başlanmıştır.",                                   # olmuş iş
    "Fabrikanın 2025 yılının son çeyreğinde devreye alınması planlanmaktaydı ve bu hedef gerçekleşmiştir.",                    # geçmiş tarih
    "Üretim ve sevkiyatların 2027 yılının ilk çeyreğine kadar tamamlanması hedeflenmektedir.",                               # müşteri işi
    "Tesisin sahibi şirketin pay devrinin 2027 yılının ilk çeyreğinde tamamlanması planlanmaktadır.",
    "Fabrikamızda planlı bakım çalışmaları nedeniyle duran üretimin Ocak 2027'de başlaması planlanmaktadır.",
    "Santral yatırımımızın devreye alınması planlanmaktadır."])                                                               # tarih yok
def test_alinmayan_cumle(metin):
    assert ky.takvim(metin, BUGUN) == []


def test_cumle_bolme_sayi_ve_kisaltmada_bolunmez():
    m = "Yatırım A.Ş. tarafından 4.000.000 Euro ile yapılmaktadır. Tesisin 2028 yılında faaliyete geçmesi planlanmaktadır."
    assert ky.cumleler(m) == ["Yatırım A.Ş. tarafından 4.000.000 Euro ile yapılmaktadır.", "Tesisin 2028 yılında faaliyete geçmesi planlanmaktadır."]


def _bildirim(no, ozet="Fabrika yatırımı hk.", konu="Özel Durum Açıklaması", kod="AAA"):
    return {"disclosureIndex": no, "stockCodes": kod, "subject": konu, "summary": ozet, "publishDate": "20.12.2026 18:00:00"}


METIN = "oda_ExplanationTextBlock| Fabrikanın 2027 yılının ilk çeyreğinde üretime başlaması planlanmaktadır."


def test_guncelle_yalniz_yeniyi_okur_okunamayani_yeniden_dener():
    istenen = []

    def getir(no):
        istenen.append(no)
        if no == "2":
            raise OSError("KAP kapattı")
        return METIN
    liste = [_bildirim(1, kod="KRDMA, KRDMB"), _bildirim(2), _bildirim(3, "Yatırımcı sunumu"), _bildirim(4, konu="Yeni İş İlişkisi")]
    d = ky.guncelle({}, BUGUN, lambda a, b: liste, getir, ara=0)
    assert sorted(istenen) == ["1", "2"] and list(d["okunamayan"]) == ["2"] and set(d["kayit"]) == {"KRDMA", "KRDMB"}
    istenen.clear()
    d = ky.guncelle(d, BUGUN, lambda a, b: liste, lambda no: istenen.append(no) or METIN, ara=0)
    assert istenen == ["2"] and not d["okunamayan"] and d["kayit"]["AAA"][0]["tarih"] == "2026-12-20" and d["tarih"] == "2026-12-28"
    assert ky.guncelle(d, date(2028, 6, 1), lambda a, b: [], None)["kayit"] == {}        # eski açıklama düşer


def test_hisse_yalniz_gelecek_hedef():
    d = {"kayit": {"AAA": [{"no": "1", "tarih": "2026-12-01", "hedef": "2027-04-01", "cumle": "a"}, {"no": "2", "tarih": "2026-05-01", "hedef": "2026-07-01", "cumle": "b"},
                           {"no": "3", "tarih": "2026-04-01", "hedef": "2027-04-01", "cumle": "c"}]}}
    assert [x["cumle"] for x in ky.hisse(d, "AAA", BUGUN)] == ["a"] and ky.hisse(d, "AAA", date(2027, 5, 1)) == []
    d["kayit"]["AAA"].reverse()     # en yeni açıklamanın hedefi geçmiş: eskisi güncel olmayabilir
    d["kayit"]["AAA"][0]["hedef"] = "2026-11-01"
    assert ky.hisse(d, "AAA", BUGUN) == []
    assert ky.hisse(d, "BBB", BUGUN) == []
