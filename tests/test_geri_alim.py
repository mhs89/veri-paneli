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


def test_suren_program():
    b = date(2026, 12, 23)
    assert g.aktif_mi({"bitis": "2026-12-30", "bildirim": "2026-01-05"}, b) and not g.aktif_mi({"bitis": "2026-12-20", "bildirim": "2026-12-19"}, b)
    assert g.aktif_mi({"bitis": None, "bildirim": "2026-12-01"}, b) and not g.aktif_mi({"bitis": None, "bildirim": "2026-08-01"}, b)
    assert not g.aktif_mi({"bitis": "2027-12-30", "bildirim": "2026-12-19", "bitti": True}, b)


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
    assert ist == [(date(2026, 12, 20), date(2026, 12, 23))] and d["okunmayan"] == 0     # okunmuş olanlar yeniden indirilmez
    assert [x["kod"] for x in g.tablo(d, date(2026, 12, 23), {"GARAN"}, {"ISCTR"})] == ["GARAN", "ARDYZ", "ISCTR"]


def test_govde_formu_keser():
    s = 'self.x([1,"42:T1,\\u003cdiv\\u003eÖzet Bilgi\\u003c/div\\u003e Deneme Yapılan Açıklama Güncelleme mi ? Hayır 38:[\\"$\\",\\"x\\"]"])'
    assert g.govde(s).strip() == "Özet Bilgi Deneme Yapılan Açıklama Güncelleme mi ? Hayır" and g.govde("<html>hata</html>") == ""
