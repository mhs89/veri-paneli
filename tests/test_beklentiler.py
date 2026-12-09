from datetime import date

import pandas as pd
import pytest

from src import beklentiler as b

PKA_METIN = """2026 yılı Kasım ayı Piyasa Katılımcıları Anketi, reel sektör ve finansal sektör temsilcilerinden oluşan 70 katılımcı
Katılımcıların cari yıl sonu tüketici enflasyonu (TÜFE) beklentisi bir önceki anket döneminde yüzde 29,63 iken, bu
anket döneminde yüzde 30,04 olmuştur. 12 ay sonrası TÜFE beklentisi bir önceki anket döneminde yüzde 23,89
iken, bu anket döneminde yüzde 24,04 olmuştur. 24 ay sonrası TÜFE beklentisi ise bir önceki anket döneminde
yüzde 17,94 iken, bu anket döneminde yüzde 18,02 olarak gerçekleşmiştir.
Katılımcıların cari yıl sonu döviz kuru (ABD Doları/TL) beklentisi bir önceki anket döneminde 51,55 TL iken, bu anket
döneminde 51,61 TL olmuştur. 12 ay sonrası döviz kuru beklentisi ise bir önceki anket döneminde 59,26 TL iken, bu
Piyasa Katılımcıları Anketi Toplu Sonuçları (*)
Cari Ay 1 Ay Sonrası 2 Ay Sonrası (Ocak - Aralık) 12 Ay Sonrası (Ocak - Aralık) 24 Ay Sonrası 5 Yıl Sonrası
Tüketici enflasyonu beklentiniz nedir? (%) 1,09 0,84 3,58 30,04 24,04 23,57 18,02 12,15
Cari Ay Sonu Cari Yıl Sonu 12 Ay Sonrası
Bankalararası döviz piyasası ABD Dolar kuru beklentiniz nedir?  (TL) 50,7323 51,6146 60,7654
BİST Repo ve Ters-Repo Pazarı'nda oluşan gecelik faiz oranı beklentiniz nedir? (%) 35,91
İlk Toplantı İkinci Toplantı Üçüncü Toplantı Cari Yıl Sonu 12 Ay Sonrası Gelecek Yıl Sonu 24 Ay Sonrası
35,00 34,30 33,37 35,00 28,90 28,19 21,92
Önümüzdeki Para Politikası Kurulu toplantıları için
"""

HTML = """
<div id="calendar-content-2" class="hide">
 <div class="text-center mt-8 mb-8 text-bold">09 Aralık 2026</div>
 <table><thead><th>Saat</th></thead>
 <tr><td class="time">16:30</td><td>ABD</td><td><span class="importance high"></span></td>
     <td>Enflasyon Oranı (Yıllık)</td><td></td><td></td><td>%3,7</td></tr></table>
 <div class="text-center mt-8 mb-8 text-bold">10 Aralık 2026</div>
 <table><tr><td class="time">14:00</td><td>TR</td><td><span class="importance high"></span></td>
     <td>TCMB Faiz Kararı</td><td></td><td></td><td>36</td></tr></table>
</div>
<div id="calendar-content-3" class="hide">
 <div class="text-center mt-8 mb-8 text-bold">03 Aralık 2026</div>
 <table><tr><td class="time">10:00</td><td>TR</td><td><span class="importance high"></span></td>
     <td>Enflasyon Oranı (Aylık)</td><td>%1,11</td><td></td><td>%2,58</td></tr></table>
 <div class="text-center mt-8 mb-8 text-bold">09 Aralık 2026</div>
 <table><tr><td class="time">16:30</td><td>ABD</td><td><span class="importance high"></span></td>
     <td>Enflasyon Oranı (Yıllık)</td><td></td><td></td><td>%3,7</td></tr></table>
</div>
"""


def test_sayi():
    assert b.sayi("%1,11") == 1.11
    assert b.sayi("4.25%") == 4.25
    assert b.sayi("50K") == 50
    assert b.sayi("-6,7") == -6.7
    assert b.sayi("1.234,5") == 1234.5
    assert b.sayi("") is None and b.sayi(None) is None and b.sayi("–") is None


def test_fed_olasiliklari_artirim():
    # Aralık vadelisi 95.93 (ort. %4.07), karar 9 Aralık, EFFR %3.89 → yaklaşık tam 25 bp artırım
    o = b.fed_olasiliklari(3.89, 95.93, date(2026, 12, 9))
    assert abs(o["sonrasi"] - (4.07 * 31 - 3.89 * 9) / 22) < 1e-9
    assert max(o["olasiliklar"], key=o["olasiliklar"].get) == 25


def test_fed_olasiliklari_kismi_ve_sonraki_ay():
    o = b.fed_olasiliklari(4.0, 100 - 4.0, date(2027, 1, 27), sonraki_ay_fiyat=100 - 3.875)
    assert o["olasiliklar"] == {-25: 0.5, 0: 0.5}
    o = b.fed_olasiliklari(4.0, 96.0, date(2027, 3, 17))
    assert o["olasiliklar"] == {0: 1.0}


def test_sonraki_fomc():
    assert b.sonraki_fomc(date(2026, 12, 8)) == date(2026, 12, 9)
    assert b.sonraki_fomc(date(2026, 12, 10)) == date(2027, 1, 27)


def test_pka_ayristir():
    p = b.pka_ayristir(PKA_METIN)
    assert p["anket"] == "2026-11"
    assert p["tufe"]["cari_ay"] == 1.09 and p["tufe"]["yil_sonu"] == 30.04 and p["tufe"]["24_ay"] == 18.02
    assert p["kur"]["yil_sonu"] == 51.6146
    assert p["faiz"]["ilk_toplanti"] == 35.0 and p["faiz"]["12_ay"] == 28.9
    assert p["onceki"] == {"tufe_yil_sonu": 29.63, "tufe_12_ay": 23.89, "tufe_24_ay": 17.94,
                           "kur_yil_sonu": 51.55, "kur_12_ay": 59.26}
    m = b.pka_metni(p)
    assert "Kasım 2026" in m and "%35.00" in m and "önceki %29.63" in m


def test_doviz_ayristir_tarih_basliklari_ve_tekillestirme():
    d = b.doviz_ayristir(HTML, "Türkiye")
    t = {(x["tarih"], x["olay"]) for x in d}
    assert (date(2026, 12, 10), "TCMB Faiz Kararı") in t
    assert (date(2026, 12, 3), "Enflasyon Oranı (Aylık)") in t
    assert sum(1 for x in d if x["olay"] == "Enflasyon Oranı (Yıllık)") == 1   # iki sekmede tekrar
    tufe = next(x for x in d if x["olay"] == "Enflasyon Oranı (Aylık)")
    assert tufe["gerceklesen"] == "%1,11" and tufe["onceki"] == "%2,58"


def _dv():
    return pd.DataFrame([
        {"tarih": date(2026, 12, 3), "saat": "10:00", "ulke": "Türkiye", "olay": "Enflasyon Oranı (Aylık)",
         "onem": "high", "gerceklesen": "%1,11", "beklenti": None, "onceki": "%2,58"},
        {"tarih": date(2026, 12, 9), "saat": "16:30", "ulke": "ABD", "olay": "Enflasyon Oranı (Yıllık)",
         "onem": "high", "gerceklesen": None, "beklenti": None, "onceki": "%3,7"},
        {"tarih": date(2026, 12, 10), "saat": "14:00", "ulke": "Türkiye", "olay": "TCMB Faiz Kararı",
         "onem": "high", "gerceklesen": None, "beklenti": None, "onceki": "36"},
    ])


def test_beklenti_kaydi_ve_sapma(tmp_path):
    ff = pd.DataFrame([{"tarih": date(2026, 12, 9), "saat": "16:30", "baslik": "CPI y/y", "beklenti": "3.8%",
                        "onceki": "3.7%"}])
    pk = b.pka_ayristir(PKA_METIN)
    # 1 Aralık'ta kayıt: TR aylık TÜFE (3 Aralık, Kasım verisi) anketin cari ay beklentisi
    yeni = b.beklenti_satirlari(ff, pk, _dv(), date(2026, 12, 1))
    ad = {(x["ulke"], x["olay"]): x["beklenti"] for x in yeni}
    assert ad[("ABD", "Enflasyon Oranı (Yıllık)")] == "3.8%"
    assert ad[("Türkiye", "Enflasyon Oranı (Aylık)")] == "1.09"
    assert ad[("Türkiye", "TCMB Faiz Kararı")] == "35.00"
    yol = tmp_path / "kayit.csv"
    k = b.kayit_guncelle(yeni, yol)
    k = b.kayit_guncelle(yeni, yol)                       # tekrar yazınca çoğalmaz
    assert len(k) == 3
    s = b.sapmalar(_dv(), k, date(2026, 11, 28), date(2026, 12, 8))
    assert len(s) == 1 and s.iloc[0]["Veri"] == "TR TÜFE (aylık)" and s.iloc[0]["Sapma"] == "+0.02"
    g = b.gelecek_tablosu(_dv(), ff, k, date(2026, 12, 8), date(2026, 12, 15))
    assert list(g["Beklenti"]) == ["3.8%", "35.00"]


def test_anket_eski_ay_tufe_icin_kullanilmaz():
    pk = b.pka_ayristir(PKA_METIN)       # Kasım anketi → yalnızca Aralık başındaki (Kasım verisi) açıklama
    dv = pd.DataFrame([{"tarih": date(2027, 1, 5), "saat": "10:00", "ulke": "Türkiye",
                        "olay": "Enflasyon Oranı (Aylık)", "onem": "high", "gerceklesen": None, "beklenti": None,
                        "onceki": "%1,11"}])
    assert b.beklenti_satirlari(None, pk, dv, date(2026, 12, 8)) == []


def test_bolum_kaynaklar_kapaliyken_cokmez(monkeypatch):
    def hata(*a, **k):
        raise ConnectionError("ağ yok")

    for ad in ("fed", "pka", "doviz_takvim", "ff_takvim"):
        monkeypatch.setattr(b, ad, hata)
    m = b.bolum(date(2026, 12, 8), kaydet=False)
    assert "## Bu hafta ne bekleniyor" in m and "Fed vadeli fiyatları alınamadı" in m


def test_bolum_sahte_verilerle(monkeypatch):
    monkeypatch.setattr(b, "fed", lambda bugun: {"toplanti": "2026-12-09", "effr": 3.89, "alt": 3.75, "ust": 4.0,
                                                 "tarih": "2026-12-07",
                                                 **b.fed_olasiliklari(3.89, 95.93, date(2026, 12, 9))})
    monkeypatch.setattr(b, "pka", lambda: b.pka_ayristir(PKA_METIN))
    monkeypatch.setattr(b, "doviz_takvim", _dv)
    monkeypatch.setattr(b, "ff_takvim", lambda: pd.DataFrame(columns=["tarih", "saat", "baslik", "beklenti", "onceki"]))
    m = b.bolum(date(2026, 12, 8), kaydet=False)
    assert "baz puan artırım" in m and "TCMB Piyasa Katılımcıları Anketi (Kasım 2026)" in m
    assert "TCMB Faiz Kararı" in m and "35.00" in m
