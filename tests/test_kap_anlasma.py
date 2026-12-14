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
