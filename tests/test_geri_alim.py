"""Geri alım tablosu (src/geri_alim.py). Metinler KAP bildirimlerinden kısaltıldı (GARAN 1713891, ISCTR 1715440, ARDYZ 1715486)."""
from datetime import date

import pytest

from src import geri_alim as g

ISCTR = ("Özet Bilgi Pay Geri Alım Programı Başlatılması Yapılan Açıklama Güncelleme mi ? Hayır Geri Alım İşleminin Niteliği Diğer "
         "Yönetim Kurulu Karar Tarihi 22.12.2026 Geri Alıma Konu Pay Miktarı (Nominal TL) 1.000.000.000 Ödenecek Azami Tutar (TL) "
         "15.000.000.000 Ek Açıklamalar uyarınca, 23 Aralık 2026 tarihinden itibaren uygulanmak üzere bir Pay Geri Alım Programı "
         "başlatılması, Genel Müdürlüğün 31.12.2027 tarihine kadar yetkilendirilmesine karar verilmiştir.")
GARAN = ("Özet Bilgi Günlük Pay Geri Alım İşlemleri Yönetim Kurulu Karar Tarihi 03.11.2026 Geri Alıma Konu Pay Miktarı (Nominal TL) "
         "85.000.000 Ödenecek Azami Tutar (TL) 11.000.000.000 Geri Alım İşlemlerinin Detayları İşleme Konu Pay İşlem Tarihi İşleme Konu "
         "Payların Nominal Tutarı (TL) Sermayeye Oranı (%) İşlem Fiyatı (TL/Adet) Varsa Bu Paylara Bağlı İmtiyazlar GARAN, TRAGARAN91N1 "
         "04.11.2026 2.474.579 0,05892 137,385 - GARAN, TRAGARAN91N1 01.12.2026 1.196 0,00003 140 - GARAN, TRAGARAN91N1 15.12.2026 "
         "1.891.000 0,04502 137,983 GARAN, TRAGARAN91N1 18.12.2026 1.222.622 0,02911 139,21 - Ek Açıklamalar 18.12.2026 tarihi itibarıyla")
ARDYZ = ("Özet Bilgi x Yönetim Kurulu Karar Tarihi 30.09.2026 Varsa Geri Alım Programının Uygulanacağı Süre 3 Ay Geri Alıma Konu Azami "
         "Pay Miktarı (Nominal TL) 5.000.000 Geri Alım İçin Ayrılan Fonun Toplam Tutarı (TL) 400.000.000 Geri Alım Yapılması Planlanan "
         "Dönem İşleme Konu Pay Başlangıç Tarihi Bitiş Tarihi Nominal Tutar (TL) Sermayeye Oranı (%) B Grubu, ARDYZ, TREARDY00023 "
         "30.09.2026 30.12.2026 5.000.000 1,55147 Geri Alım İşlemlerinin Detayları İşleme Konu Pay İşlem Tarihi Program Çerçevesinde Daha "
         "Önce Geri Alınan Payların Nominal Tutarı (TL) B Grubu, ARDYZ, TREARDY00023 {ilk} B Grubu, ARDYZ, TREARDY00023 02.10.2026 55.000 "
         "0,01707 65,727 65.000 Ek Açıklamalar .")


def test_yeni_program_henuz_alim_yok():
    p = g.coz(ISCTR)
    assert (p["karar"], p["bas"], p["bitis"], p["limit_tl"]) == ("2026-12-22", "2026-12-23", "2027-12-31", 15e9)
    assert p["alim_nominal"] == 0 and p["son_alim"] is None and p["eksik"] == {}


def test_alimlar_toplanir_eksik_bitis_nedeniyle_yazilir():
    p = g.coz(GARAN)
    assert p["islem"] == 4 and p["alim_nominal"] == 2474579 + 1196 + 1891000 + 1222622
    assert p["alim_oran"] == pytest.approx(0.13308) and p["son_alim"] == "2026-12-18" and p["kod"] == "GARAN"
    assert p["alim_tl"] == pytest.approx(2474579 * 137.385 + 1196 * 140 + 1891000 * 137.983 + 1222622 * 139.21)
    assert p["bitis"] is None and "bitiş" in p["eksik"]["bitis"]


def test_planli_program_ve_yalniz_son_alimlari_yazan_bildirim():
    p = g.coz(ARDYZ.format(ilk="01.10.2026 65.000 0,02017 61,192 0"))
    assert (p["bas"], p["bitis"], p["limit_nominal"], p["limit_oran"]) == ("2026-09-30", "2026-12-30", 5e6, 1.55147)
    assert p["alim_tl"] == pytest.approx(65000 * 61.192 + 55000 * 65.727) and p["alim_nominal"] == 120000
    p = g.coz(ARDYZ.format(ilk=""))                       # ilk satırdan önce 65.000 pay alınmış, fiyatı yazmıyor
    assert p["alim_nominal"] == 120000 and p["alim_tl"] is None and "alim_tl" in p["eksik"]


BASLIK = ("İşleme Konu Pay İşlem Tarihi İşleme Konu Payların Nominal Tutarı (TL) Sermayeye Oranı (%) İşlem Fiyatı (TL/Adet) Program "
          "Çerçevesinde Daha Önce Geri Alınan Payların Nominal Tutarı (TL) Varsa Bu Paylara Bağlı İmtiyazlar ")


def _form(karar, limit, satirlar, son=" Ek Açıklamalar .", baslik=BASLIK, sure="3 yıl"):
    return (f"Özet Bilgi x Yönetim Kurulu Karar Tarihi {karar} Varsa Geri Alım Programının Uygulanacağı Süre {sure} Geri Alıma Konu Azami Pay "
            f"Miktarı (Nominal TL) 1.000.000 Geri Alım İçin Ayrılan Fonun Toplam Tutarı (TL) {limit} Geri Alım İşlemlerinin Detayları "
            f"{baslik}{satirlar}{son}")


def test_kapanis_ve_satis_tablolari_alim_sayilmaz():
    p = g.coz(_form("06.12.2023", "800.000.000", "B Grubu, ODAS, TREODAS00014 23.10.2026 5.000.000 0,35714 4,491 0 Yoktur B Grubu, ODAS, "      # 1708960
                    "TREODAS00014 11.11.2026 3.000.000 0,21429 4,576 5.000.000 Yoktur", " Geri Alım İşleminin Sona Ermesi İşleme Konu Pay B Grubu, "
                    "ODAS, TREODAS00014 06.12.2023 06.12.2026 9,94 7,545 173.541.000 İç Kaynaklar 23.000.000 1,64 Geri Alım Programı Sonlandı mı? "
                    "Evet Ek Açıklamalar süre doldu."))
    assert p["islem"] == 2 and p["alim_nominal"] == 8e6 and p["bitti"] and p["son_alim"] == "2026-11-11"
    p = g.coz(_form("30.04.2025", "300.000.000", "ORGE, TREORGE00011 17.12.2026 50.000 0,0125 17,15 0 -", " Program Süresince Elden Çıkarılan "  # 1713401
                    "Geri Alınmış Paylar İşleme Konu Pay ORGE, TREORGE00011 24.04.2026 1.980.206 22.489.210,9 80 Bulunmamaktadır. Ek Açıklamalar ."))
    assert p["alim_nominal"] == 50000 and p["alim_oran"] == 0.0125 and not p["bitti"]


def test_sinir_asimi_dogrulanir_ya_da_toplam_bos_kalir():
    iki = "BLUME, TREMETU00012 22.09.2026 900.000 0,5 30 0 BLUME, TREMETU00012 16.12.2026 900.000 0,5 32 {}"                             # 1712819
    p = g.coz(_form("22.09.2026", "30.000.000", iki.format("900.000")))        # kümülatif sütun toplamı doğruluyor
    assert p["alim_tl"] == 900000 * 62 and p["limit_tl"] == 30e6 and p["sinir_asildi"]
    p = g.coz(_form("22.09.2026", "30.000.000", iki.format("100.000")))        # doğrulamıyor: toplam gösterilmez
    assert p["alim_tl"] is None and p["alim_oran"] is None and p["limit_tl"] == 30e6 and "alim_tl" in p["eksik"]


def test_onceki_sutununda_tl_yaziyorsa_pay_sayilmaz():
    p = g.coz(_form("01.09.2026", "1.000.000.000", "B Grubu, BSOKE, TRABSOKE91F5 01.09.2026 11.397.816 0,71236 23,68 269.900.282,88"))    # 1657026
    assert p["alim_nominal"] == 11397816 and p["alim_oran"] == 0.71236 and p["alim_tl"] == pytest.approx(269900282.88)


def test_eski_programin_alimlari_ve_surede_yazan_bitis():
    b = BASLIK.replace("Program Çerçevesinde Daha Önce Geri Alınan Payların Nominal Tutarı (TL) ", "")
    p = g.coz(_form("20.08.2026", "12.000.000", "B Grubu, EUYO, TREEURY00011 06.04.2017 164.379 0,82 0,89 Yoktur. B Grubu, EUYO, "           # 1712651
                    "TREEURY00011 21.08.2026 100.000 0,5 2 Yoktur.", baslik=b))
    assert p["islem"] == 1 and p["alim_nominal"] == 100000 and p["alim_tl"] == 200000
    p = g.coz("Özet Bilgi x Yönetim Kurulu Karar Tarihi 14.04.2026 Varsa Geri Alım Programının Uygulanacağı Süre Geri alım programı "          # 1594421
              "27/03/2029 tarihinde sona erecektir. Geri Alıma Konu Azami Pay Miktarı (Nominal TL) 250.000.000 Geri Alım İçin Ayrılan Fonun "
              "Toplam Tutarı (TL) 1.500.000.000 Ek Açıklamalar .")
    assert p["bitis"] == "2029-03-27" and p["alim_nominal"] == 0 and not p["bitti"]


def test_suren_program():
    b = date(2026, 12, 23)
    assert g.aktif_mi({"bitis": "2026-12-30", "bildirim": "2026-01-05"}, b) and not g.aktif_mi({"bitis": "2026-12-20", "bildirim": "2026-12-19"}, b)
    assert g.aktif_mi({"bitis": None, "bildirim": "2026-12-01"}, b) and not g.aktif_mi({"bitis": None, "bildirim": "2026-08-01"}, b)
    vakbn = {"bitis": None, "bildirim": "2026-09-22", "karar": "2025-03-20", "sure_ay": 36}
    assert g.aktif_mi(vakbn, b) and not g.aktif_mi({**vakbn, "sure_ay": 12}, b)
    assert not g.aktif_mi({"bitis": "2027-12-30", "bildirim": "2026-12-19", "bitti": True}, b)


@pytest.mark.parametrize("metin,beklenen", [
    ("3 yıl", (None, 36)), ("Onaylandığı 27.05.2025 tarihli Genel Kurul Toplantısından itibaren azami 3 (üç) YIL.", (None, 36)),
    ("6 (altı) ay", (None, 6)), ("Yönetim Kurulu karar tarihinden itibaren bir yıl", (None, 12)), ("2026-2027 takvim yılları", (None, None)),
    ("6 ay (10.07.2026- 09.01.2027)", ("2027-01-09", None)), ("23.09.2026-23.09.2027", ("2027-09-23", None)), ("2", (None, None)),
    ("30.09.2027 tarihine kadar", ("2027-09-30", None)), (None, (None, None))])
def test_sure(metin, beklenen):
    assert g.sure_coz(metin) == beklenen


def test_guncelle_yalniz_yeni_bildirimi_indirir_ve_okunamayani_yeniden_dener():
    ist = []

    def liste(a, b):
        ist.append((a, b))
        return [{"no": "1", "kodlar": ["ARDYZ"], "zaman": "2026-12-21T09:00:00"}, {"no": "2", "kodlar": ["GARAN", "TGB"], "zaman": "2026-12-18T19:00:00"},
                {"no": "3", "kodlar": ["ISATR", "ISCTR"], "zaman": "2026-12-22T20:18:45"}] if b == date(2026, 12, 23) else []

    def indir(no):
        if no == "1":
            raise RuntimeError("KAP kapalı")
        return {"2": GARAN, "3": ISCTR}[no]
    d = g.guncelle({}, date(2026, 12, 23), liste, indir)
    assert ist[0][0] == date(2025, 12, 23) and d["okunmayan"] == 1 and set(d["program"]) == {"GARAN,TGB", "ISATR,ISCTR"}
    t = g.tablo(d, date(2026, 12, 23), {"GARAN", "ISCTR"}, {"GARAN", "ISCTR", "ARDYZ"})
    assert [(x["kod"], x["banka"]) for x in t] == [("GARAN", True), ("ISCTR", True)]
    ist.clear()
    d = g.guncelle(d, date(2026, 12, 23), liste, lambda no: ARDYZ.format(ilk="01.10.2026 65.000 0,02017 61,192 0") if no == "1" else 1 / 0)
    sira = []
    g.guncelle({}, date(2026, 12, 23), liste, lambda no: sira.append(no) or GARAN, once={"GARAN"})
    assert sira[0] == "2"                                                                 # önce bankalar okunur
    assert ist[:1] == [(date(2026, 12, 20), date(2026, 12, 23))] and d["okunmayan"] == 0     # okunmuş olanlar yeniden indirilmez
    assert [x["kod"] for x in g.tablo(d, date(2026, 12, 23), {"GARAN"}, {"ISCTR"})] == ["GARAN", "ARDYZ", "ISCTR"]


def test_govde_formu_keser():
    s = 'self.x([1,"42:T1,\\u003cdiv\\u003eÖzet Bilgi\\u003c/div\\u003e Deneme Yapılan Açıklama Güncelleme mi ? Hayır 38:[\\"$\\",\\"x\\"]"])'
    assert g.govde(s).strip() == "Özet Bilgi Deneme Yapılan Açıklama Güncelleme mi ? Hayır" and g.govde("<html>hata</html>") == ""
