from datetime import datetime

import pandas as pd
import pytest

from src import kap_anlasma as ka

ORNEKLER = [
    ("ASELSAN ile ROKETSAN arasında ... toplam tutarı 1.281.101.744 Avro olan sözleşmeler imzalanmıştır. "
     "Agreements ... total valuing EUR 1.281.101.744.", 1_281_101_744, "EUR"),
    ("TEİAŞ ... 2025/2080014 ihale kayıt numaralı, \"İTM.546 Referanslı 154 kV\" işi kapsamında, 376.990.000,00 TL "
     "bedelle en avantajlı teklif ... 06.01.2026 tarihli", 376_990_000, "TL"),
    ("250 MWh kapasiteli ... toplam 58.600.000 ABD doları tutarında sözleşme imzalanmıştır. 2025 yılında",
     58_600_000, "USD"),
    ("Açıklamalar kısmında belirtilmiştir. ... 3.312.000,00 EUR + KDV tutarında sözleşme. A contract amounting to "
     "EUR 3,312,000.00", 3_312_000, "EUR"),
    ("toplam 1.845.000 ABD Doları tutarında sipariş almıştır. USD 1.845.000", 1_845_000, "USD"),
    ("yaklaşık 12,5 milyon USD tutarında", 12_500_000, "USD"),
    ("KDV hariç 2,3 milyar TL bedelle", 2_300_000_000, "TL"),
    ("USD 4.500.000 tutarında", 4_500_000, "USD"),
    ("250.000.000 Türk Lirası", 250_000_000, "TL"),
]


@pytest.mark.parametrize("metin,tutar,para", ORNEKLER)
def test_tutar_bul(metin, tutar, para):
    t, p, baglam = ka.tutar_bul(metin)
    assert p == para and t == pytest.approx(tutar)
    assert baglam


def test_tutar_yok():
    assert ka.tutar_bul("Şirketimiz yeni bir müşteriyle 250 MWh kapasiteli sözleşme imzalamıştır.") is None
    assert ka.tutar_bul("KTLEV ve TEİAŞ arasında 16.02.2026 tarihinde") is None


def test_tur():
    assert ka.tur("Yeni İş İlişkisi") == "Yeni iş ilişkisi"
    assert ka.tur("İhale Süreci / Sonucu") == "İhale"
    assert ka.tur("Sözleşme İmzalanması") == "Sözleşme"
    assert ka.tur("Özel Durum Açıklaması (Genel)") is None
    assert ka.tur("Pay Bazında Devre Kesici Bildirimi") is None


def test_bildirim_metni():
    sayfa = ('xx \\u003cdiv\\u003eoda_ExplanationTextBlock| Şirketimiz 1.000.000 USD tutarında sözleşme '
             'imzalamıştır.\\u003c/div\\u003e 39:["$","$L43",null,{"a":1}] 500 TL')
    m = ka.bildirim_metni(sayfa)
    assert "1.000.000 USD" in m and "500 TL" not in m
    assert ka.bildirim_metni("sayfa yok") == ""


def test_hesapla_oran():
    fiyat = pd.Series([10.0, 10.0, 20.0], index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-14"]))
    kur = {"USD": pd.Series([40.0], index=pd.to_datetime(["2026-12-01"]))}
    b = {"no": "1", "kod": "ABC", "baslik": "Yeni İş İlişkisi", "zaman": datetime(2026, 12, 2, 10, 0)}
    k = ka.hesapla(b, "toplam 5.000.000 ABD Doları tutarında", kur, pd_mn_simdi=2000.0, fiyat=fiyat)
    # önceki kapanış 01.12 = 10; o günkü PD = 2000 × 10/20 = 1000 mn TL; tutar 200 mn TL -> %20
    assert k["durum"] == "tamam" and k["kapanis_tarihi"] == "2026-12-01"
    assert k["piyasa_degeri_mn_tl"] == pytest.approx(1000)
    assert k["oran"] == pytest.approx(0.2)
    assert "piyasa değerinin %20,0" in ka.satir_metni(k)
    # akşam bildirimi: aynı günün kapanışı "önce" sayılır
    b2 = {**b, "zaman": datetime(2026, 12, 2, 19, 0)}
    assert ka.hesapla(b2, "5.000.000 USD", kur, 2000.0, fiyat)["kapanis_tarihi"] == "2026-12-02"


def test_hesapla_durumlar():
    b = {"no": "2", "kod": "ABC", "baslik": "Yeni İş İlişkisi", "zaman": datetime(2026, 12, 2, 10, 0)}
    assert ka.hesapla(b, "", {}, None, None)["durum"] == "sayfa_okunamadi"
    assert ka.hesapla(b, "tutarı açıklanmamıştır", {}, None, None)["durum"] == "tutar_yok"
    assert ka.hesapla(b, "5.000.000 USD", {}, None, None)["durum"] == "kur_yok"
    k = ka.hesapla(b, "5.000.000 TL", {}, None, None)
    assert k["durum"] == "pd_yok" and "oranlanamadı" in ka.satir_metni(k)


def test_kaydet_ve_hisse(tmp_path):
    yol = tmp_path / "k.csv"
    ka.kaydet([{"no": "5", "tarih": "2026-12-01", "saat": "10:00", "kod": "ABC", "durum": "tutar_yok"}], yol)
    df = ka.kaydet([{"no": "5", "tarih": "2026-12-01", "saat": "10:00", "kod": "ABC", "durum": "tamam", "oran": 0.1,
                     "tutar": 1e6, "para": "TL", "tutar_tl": 1e6}], yol)
    assert len(df) == 1 and ka.oku(yol)["durum"].iloc[0] == "tamam"
    assert ka.adaylar([{"kod": "ABC", "baslik": "Yeni İş İlişkisi", "url": "https://x/tr/Bildirim/5",
                        "tarih_saat": "01.12.2026 10:00:00"},
                       {"kod": "ABC", "baslik": "Yeni İş İlişkisi", "url": "https://x/tr/Bildirim/6",
                        "tarih_saat": "01.12.2026 11:00:00"}], {"5"})[0]["no"] == "6"


def test_metinler():
    assert ka.tutar_metni(58_600_000, "USD") == "58,6 mn USD"
    assert ka.tutar_metni(1_281_101_744, "EUR") == "1,3 mlr EUR"
    assert ka.oran_metni(0.0034) == "%0,34"


def test_birim_fiyat_ve_haric():
    assert ka.tutar_bul("baz LME bakır fiyatının 13.750 USD/ton olması esas alınarak 7.160.000 USD tutarında")[0] == 7_160_000
    assert ka.tur("Esas Sözleşme Tadili") is None
    assert ka.tur("Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim") is None


def test_ihale_olumsuz():
    b = {"no": "3", "kod": "ABC", "baslik": "İhale Süreci / Sonucu", "zaman": datetime(2026, 12, 2, 10, 0)}
    k = ka.hesapla(b, "ihale Şirketimiz uhdesinde kalmamıştır. Toplam 16.200.000.000 TL", {}, None, None)
    assert k["durum"] == "ihale_olumsuz" and ka.satir_metni(k) is None


def test_fiyat_onbellegi_eskiyince_yenilenir(tmp_path, monkeypatch):
    """14.12.2026: sabah yazılan günlük önbellek gün boyu önceki kapanışı gösteriyordu."""
    pytest.importorskip("pyarrow")
    import os
    import sys
    import types
    from src import veri
    monkeypatch.setattr(veri, "ONBELLEK", tmp_path)
    eski = pd.DataFrame({"Close": [1.0]}, index=pd.to_datetime(["2026-12-11"]))
    yol = veri._onbellek_yolu("ABC", "1y")
    eski.to_parquet(yol)
    os.utime(yol, (0, 0))
    yeni = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-11", "2026-12-14"]))
    sahte = types.SimpleNamespace(Ticker=lambda kod: types.SimpleNamespace(history=lambda **k: yeni))
    monkeypatch.setitem(sys.modules, "borsapy", sahte)
    monkeypatch.setattr(veri, "kurumsal_islem_duzelt", lambda df, kod="": df)
    assert len(veri.fiyat_gecmisi("ABC", "1y")) == 1                      # varsayılan: gün içi önbellek
    assert len(veri.fiyat_gecmisi("ABC", "1y", azami_yas_dk=15)) == 2     # eskimiş: yeniden indirilir
    os.utime(yol, (0, 0))
    assert veri.onbellek_tazele("ABC", "1y", 15) and not yol.exists()


@pytest.mark.parametrize("metin,tutar,para", [
    ("kapsamında, toplam 1.880.900.000,- TL (yaklaşık 36.953.000,- USD) tutarında", 1_880_900_000, "TL"),
    ("için 3.000.000.-EUR garanti ücret", 3_000_000, "EUR"),
    ("Sipariş bedelleri 1.060.000 (BirMilyonAltmışBin) USD ve", 1_060_000, "USD"),
    ("$ 24.399.000 (YirmiDörtMilyon) tutarında", 24_399_000, "USD")])
def test_tutar_yazimlari(metin, tutar, para):
    assert ka.tutar_bul(metin)[:2] == (tutar, para)


def test_ingilizce_yazim_ve_sayfa_artigi_tutar_sayilmaz():
    assert ka.tutar_bul("amounting to EUR 14,900,000 and TRY 825,679,030") is None
    m = ka.bildirim_metni('oda_ExplanationTextBlock| tutar yok 3a:["$","$L44",null] 500 TL')
    assert "500" not in m and ka.tutar_bul(m) is None


KUR = {"TL": 1.0, "EUR": 55.0, "USD": 51.0}


@pytest.mark.parametrize("metin,tutar_tl,beklenen", [   # Aralık 2026'nın gerçek bildirim cümleleri
    ("Şirketimiz toplam 76.445.000,00 Euro (yaklaşık 4.208.526.585,00 Türk Lirası) bedelli sözleşme imzalamıştır.", 76_445_000 * 55, "temiz"),
    ("X-Y Technology konsorsiyumu olarak toplam 23.804.933 Euro tutarında sözleşme; üstlendiğimiz işlerin bedeli 5.270.600 Avro", 23_804_933 * 55, "ortaklik"),
    ("toplam 670 milyon Avro (yaklaşık 750 milyon ABD Doları) yatırım yapılması öngörülmektedir", 670e6 * 55, "yatirim"),
    ("Projesi'nde 719.280.250 TL tutarındaki kesilen faturalar toplamı 34.269.010 TL artışla 753.549.260 TL tutarına ulaşmıştır", 719_280_250, "suren_is"),
    ("Profesyonel futbolcu ile anlaşma sağlanmıştır; oyuncuya 3.000.000.-EUR garanti ücret", 3e6 * 55, "gider"),
    ("Sözleşmenin tutarı 9.000.000 USD olup ilk yıl 3 milyon ABD Doları öngörülmektedir", 9e6 * 51, "cok_tutar"),
    ("Şirketimiz ile A.Ş. arasındaki 5.000.000 USD tutarlı sözleşme feshedilmiştir", 5e6 * 51, "iptal")])
def test_kontrol(metin, tutar_tl, beklenen):
    assert ka.kontrol(metin, tutar_tl, KUR) == beklenen


def test_kontrol_tedarikci_bildirimi_giderdir():
    m = ("oda_NatureOfTheOtherPartyWithWhichNewBusinessRelationWillStart| Niteliği Nature Tedarikçi (Supplier) "
         "oda_ExplanationTextBlock| 5.000.000 USD tutarında sözleşme imzalanmıştır.")
    assert ka.kontrol(m, 5e6 * 51, KUR) == "gider"


def test_ortak_ihalede_sirketin_payi_alinir():
    m = ("oda_TenderValue| İhale Bedeli Tender Value 100.000.000 TL oda_ShareOfCompanyInTenderValue| Share 40.000.000 TL "
         "oda_ExplanationTextBlock| İş ortaklığımız 100.000.000 TL bedelli ihaleyi kazanmıştır.")
    b = {"no": "9", "kod": "ABC", "baslik": "İhale Süreci / Sonucu", "zaman": datetime(2026, 12, 2, 10, 0)}
    k = ka.hesapla(b, m, {}, None, None)
    assert k["tutar"] == 40_000_000 and k["asama"] == "ihale" and k["kontrol"] == "cok_tutar"   # kuşkuda temiz denmez


def test_asama():
    assert ka.asama("ihale üzerimizde kalmış olup sözleşme imzalanması için davet beklenmektedir") == "ihale"
    assert ka.asama("ihalesine ilişkin sözleşme imzalanmıştır") == "imzali"
    assert ka.asama("ürün satışı çerçeve sözleşmesi imzalanmıştır") == "cerceve"
    assert ka.asama("yaklaşık 127 milyon ABD doları tutarında yeni satış siparişleri almıştır") == "imzali"


def _satir(no, kod, tarih, oran, tutar=1e8, **ek):
    return {"no": no, "tarih": tarih, "saat": "10:00", "kod": kod, "baslik": "Yeni İş İlişkisi", "tur": "Yeni iş ilişkisi",
            "tutar": tutar, "para": "TL", "tutar_tl": tutar, "oran": oran, "durum": "tamam", "kontrol": "temiz", "asama": "imzali", **ek}


def test_buyukler():
    from datetime import date
    df = pd.DataFrame([
        _satir("1", "AAA", "2026-12-01", 0.08, asama="ihale"), _satir("2", "AAA", "2026-12-20", 0.09),   # ihale sonra sözleşme
        _satir("3", "BBB", "2026-12-10", 0.30), _satir("4", "CCC", "2026-12-10", 0.05), _satir("5", "DDD", "2026-11-20", 0.50),
        _satir("6", "EEE", "2026-12-11", 0.67, kontrol="ortaklik"), _satir("7", "FFF", "2026-12-11", 0.67, kontrol=None),
        _satir("8", "GGG", "2026-12-11", None, durum="tutar_yok"), _satir("9", "HHH", "2026-12-11", None, durum="ihale_olumsuz")])
    temiz, kuskulu, okunamayan = ka.buyukler(df, date(2026, 12, 24))
    assert list(temiz["no"]) == ["3", "2"] and list(kuskulu["no"]) == ["6"] and okunamayan == 2
    assert "ortaklık" in ka.satir_metni(kuskulu.iloc[0]) and "piyasa değerinin" not in ka.satir_metni(kuskulu.iloc[0])
    assert ka.buyukler(pd.DataFrame())[2] == 0


def test_buyukler_ayni_sirketin_cerceve_sozlesmeleri():
    from datetime import date
    df = pd.DataFrame([_satir("1", "AAA", "2026-12-21", 0.10, 1.5e9, asama="cerceve"),   # "toplam 5 satış noktası"
                       _satir("2", "AAA", "2026-12-24", 0.14, 2.0e9, asama="cerceve"),   # "toplam 7 satış noktası"
                       _satir("3", "BBB", "2026-12-21", 0.10, 1e9), _satir("4", "BBB", "2026-12-22", 0.10, 2e9)])
    temiz, kuskulu, _ = ka.buyukler(df, date(2026, 12, 24))
    assert sorted(temiz["no"]) == ["2", "3", "4"] and kuskulu[["no", "kontrol"]].values.tolist() == [["1", "yinelenen"]]


def _sahte_kaynaklar(tmp_path, monkeypatch) -> datetime:
    for ad in ("DOSYA", "DURUM", "OZET"):
        monkeypatch.setattr(ka, ad, tmp_path / ad)
    monkeypatch.setattr(ka.kaydet, "__defaults__", (tmp_path / "DOSYA",))
    monkeypatch.setattr(ka.oku, "__defaults__", (tmp_path / "DOSYA",))
    monkeypatch.setattr(ka.time, "sleep", lambda s: None)
    from src import veri
    bugun = datetime.now()
    seri = pd.DataFrame({"Close": [10.0, 10.0]}, index=[pd.Timestamp(bugun.date()) - pd.Timedelta(days=9), pd.Timestamp(bugun.date())])
    monkeypatch.setattr(veri, "fiyat_gecmisi", lambda *a, **k: seri)
    monkeypatch.setattr(ka, "_piyasa_degerleri", lambda: {"ISCTR": 1000.0})
    monkeypatch.setattr(ka, "EN_AZ_PD", 1)
    monkeypatch.setattr(ka, "SAYAC", {})
    monkeypatch.setattr(ka, "kurlar", lambda *a, **k: {p: pd.Series([40.0], index=[pd.Timestamp("2020-01-01")]) for p in ("USD", "EUR", "GBP")})
    monkeypatch.setattr(ka, "_liste_sor", lambda a, b: [
        {"kodlar": ["ISATR", "ISCTR"], "baslik": "Yeni İş İlişkisi", "url": "https://x/tr/Bildirim/7", "tarih_saat": f"{b:%d.%m.%Y} 10:00:00"}])
    return bugun


def test_okunamayan_sayfa_eski_kaydi_silmez_ve_eski_satir_yeniden_okunur(tmp_path, monkeypatch):
    bugun = _sahte_kaynaklar(tmp_path, monkeypatch)
    eski = {k: v for k, v in _satir("7", "ISCTR", f"{bugun:%Y-%m-%d}", 0.2).items() if k not in ("kontrol", "asama")}
    ka.kaydet([eski])

    def kapali(no):
        raise RuntimeError("KAP kapalı")
    monkeypatch.setattr(ka, "_getir", kapali)
    ka.calistir(gun=5)
    assert ka.oku()["durum"].tolist() == ["tamam"]
    monkeypatch.setattr(ka, "_getir", lambda no: "oda_ExplanationTextBlock| 100.000.000 TL tutarında sözleşme imzalanmıştır.")
    ka.calistir(gun=5)
    r = ka.oku().iloc[0]
    assert (r["kod"], r["oran"], r["kontrol"], r["asama"]) == ("ISCTR", 0.1, "temiz", "imzali")
    assert ka.son_tarama(tmp_path / "DURUM") == f"{datetime.now():%Y-%m-%d}"


METIN = "oda_ExplanationTextBlock| 100.000.000 TL tutarında sözleşme imzalanmıştır."


@pytest.mark.parametrize("bozuk", [TimeoutError("zaman aşımı"), {}])   # yanıt yok ya da yarım yanıt
def test_is_yatirim_gec_yanit_verirse_kendisi_yeniden_dener(tmp_path, monkeypatch, bozuk):
    _sahte_kaynaklar(tmp_path, monkeypatch)
    monkeypatch.setattr(ka, "_getir", lambda no: METIN)
    yanitlar, beklenen = [bozuk, bozuk, {"ISCTR": 1000.0}], []

    def pd_al():
        y = yanitlar.pop(0)
        if isinstance(y, Exception):
            raise y
        return y
    monkeypatch.setattr(ka, "_piyasa_degerleri", pd_al)
    monkeypatch.setattr(ka.time, "sleep", beklenen.append)
    o = ka.calistir(gun=5)
    assert beklenen[:2] == [60, 180] and o["yeni"] == 1 and ka.oku().iloc[0]["oran"] == 0.1
    assert "İş Yatırım yeniden denendi" in (tmp_path / "OZET").read_text(encoding="utf-8")


@pytest.mark.parametrize("kaynak", ["_piyasa_degerleri", "_liste", "kurlar"])
def test_kaynak_hic_gelmezse_kayit_ve_tarihi_degismez(tmp_path, monkeypatch, kaynak):
    _sahte_kaynaklar(tmp_path, monkeypatch)
    ka.kaydet([_satir("1", "AAA", "2026-12-01", 0.1)])
    (tmp_path / "DURUM").write_text('{"tarih": "2026-12-01"}', encoding="utf-8")
    once = (tmp_path / "DOSYA").read_bytes()

    def kapali(*a, **k):
        raise TimeoutError("zaman aşımı")
    monkeypatch.setattr(ka, kaynak, kapali)
    with pytest.raises(RuntimeError, match="kayıt değiştirilmedi"):
        ka.calistir(gun=5)
    assert (tmp_path / "DOSYA").read_bytes() == once and ka.son_tarama(tmp_path / "DURUM") == "2026-12-01"


def test_kuru_ya_da_piyasa_degeri_eksik_satir_sonraki_kosuda_tamamlanir(tmp_path, monkeypatch):
    bugun = _sahte_kaynaklar(tmp_path, monkeypatch)
    monkeypatch.setattr(ka, "_getir", lambda no: METIN)
    ka.kaydet([{**_satir("7", "ISCTR", f"{bugun:%Y-%m-%d}", None), "durum": "pd_yok"}])
    ka.calistir(gun=5)
    r = ka.oku().iloc[0]
    assert (r["durum"], r["oran"]) == ("tamam", 0.1)
    ka.kaydet([{**_satir("7", "ISCTR", f"{bugun:%Y-%m-%d}", None), "durum": "kur_yok"}])   # yarım satır tam satırı silmez
    assert ka.oku().iloc[0]["durum"] == "tamam"
