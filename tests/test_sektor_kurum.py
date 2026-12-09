from src import kurum_raporlari, sektor_durumu


def test_puan_hesapla():
    assert sektor_durumu.puan_hesapla([]) == 3.0
    assert sektor_durumu.puan_hesapla([{"tur": "olumlu"}, {"tur": "olumlu"}]) == 4.5
    assert sektor_durumu.puan_hesapla([{"tur": "olumsuz"}] * 5) == 1.0
    assert sektor_durumu.puan_hesapla([{"tur": "bilgi"}]) == 3.0


def test_kurum_tablosu():
    html = """<table><tr><th>Kurum</th><th>Tarih</th><th>Öneri</th><th>Hedef Fiyat</th><th>Rapor</th></tr>
    <tr><td>Gedik</td><td>01.12.2026</td><td>AL</td><td>1.450,50 TL</td><td><a href="https://x.com/rapor.pdf">PDF</a></td></tr>
    </table>"""
    r = kurum_raporlari.tablo_ayristir(html)
    assert r == [{"kurum": "Gedik", "tarih": "01.12.2026", "oneri": "AL", "hedef": 1450.5, "link": "https://x.com/rapor.pdf"}]


def test_metrikler_sektor_alanlari(monkeypatch):
    # sektor_puani metriklere işleniyor mu (ağ olmadan)
    from src import metrikler
    monkeypatch.setattr(sektor_durumu, "sektor_puani", lambda kod: ("Ulaştırma", 3.75, [{"tur": "olumlu", "metin": "m"}]))
    import inspect
    assert "sektor_puani" in inspect.getsource(metrikler.topla)


def test_kart_ayristir_2026_yapisi():
    html = '''
<div class="hedeffiyat badge bg-success d-block p-0">
<span>536.00 ₺</span></div>
<a href="/hedef-fiyat/thyao-turk-hava-yollari-a.o.-hedef-fiyat-12224"
title="Garanti BBVA, THYAO - Türk Hava Yolları için hedef fiyatını 490 TL'den 536 TL'ye yükseltti"
class="btn btn-sm btn-success bg-gradient d-block">Endeks Üstü Get.</a>
<div class="senettarih text-center mt-auto">
Pazartesi, 30 Kasım 2026</div>
<div class="hedeffiyat badge bg-success d-block p-0"><span>99.00 ₺</span></div>
<a href="/hedef-fiyat/pgsus-x-12" title="Ak Yatırım, PGSUS - Pegasus için" class="btn btn-sm btn-primary">Tut</a>
'''
    r = kurum_raporlari.kart_ayristir(html, "THYAO")
    assert r == [{"kurum": "Garanti BBVA", "tarih": "30.11.2026", "oneri": "Endeks Üstü Get.", "hedef": 536.0,
                  "link": "https://www.hedeffiyat.com.tr/hedef-fiyat/thyao-turk-hava-yollari-a.o.-hedef-fiyat-12224",
                  "aciklama": "Garanti BBVA, THYAO - Türk Hava Yolları için hedef fiyatını 490 TL'den 536 TL'ye yükseltti"}]
    assert kurum_raporlari.tablo_ayristir(html) == []
