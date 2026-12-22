"""Hisse sayfasının "Neden" ve "Bilanço" parçaları: kısa satır, küçük tablo, açılır bölüm yok (ağ yok)."""
from datetime import datetime, timedelta
from html import unescape

import pytest

from src import bilanco_analisti as ba, hisse_ekrani as he, sirket_raporu as sr
from test_bilanco_analisti import IYI, akim, analiz, bakiye, rapor, yil, _borc, _finans

ZAMAN = datetime(2026, 12, 22, 11, 41)


def satir(a, ad):
    return next((x["durum"], x["metin"]) for x in a["satirlar"] if x["ad"] == ad)


def tablo(a, ad):
    return next((t["once"], t["simdi"], t["fark"], t["iyi"]) for t in a["tablo"] if t["ad"].startswith(ad))


@pytest.mark.parametrize("simdi, once, d, beklenen", [
    (120, 100, 0.2, ("+%20", True)), (80, 100, -0.2, ("−%20", False)), (101, 100, 0.01, ("+%1", None)), (350, 100, 2.5, ("3,5 katı", True)),
    (5, -3, None, ("kâra geçti", True)), (-5, 3, None, ("zarara döndü", False)), (-2, -3, None, ("zarar küçüldü", True)),
    (-5, -3, None, ("zarar büyüdü", False)), (5, None, None, ("–", None))])
def test_fark_hucresi(simdi, once, d, beklenen):
    assert ba.fark_metni(simdi, once, d) == beklenen


def test_tablo_farki_enflasyondan_arindirilir():
    son = rapor(**IYI, c=akim(1150, 330, 115, genel_yonetim=-100), c0=akim(1000, 300, 100, genel_yonetim=-100))
    a = analiz(son, yil(1800))                                      # enflasyon muhasebesi yok, TÜFE %30
    assert tablo(a, "Satış") == ("1,0 mr", "1,1 mr", "−%12", False)
    assert a["tablo_notu"] == "2026 3. çeyrek. Farktan yıllık enflasyon (%30) düşüldü"
    son["bil0"] = bakiye(1800 * 1.24)                               # enflasyon muhasebesi var: şirketin kendi rakamı
    a = analiz(son, yil(1800))
    assert tablo(a, "Satış")[2:] == ("+%15", True) and a["tablo_notu"].endswith("Rakamlar enflasyondan arındırılmış")
    son["bil0"] = bakiye(1800)
    assert "enflasyon düşülmedi" in analiz(son, yil(1800), tufe=lambda h, k: None)["tablo_notu"]


def test_kisa_satirlar_sanayi():
    a = _borc(bakiye(2000, 100, uv=780), bakiye(1800, 100, uv=240))
    assert satir(a, "Borç yükü") == ("zayif", "FAVÖK'ün 4,0 katı, yıl sonunda 1,0")
    assert tablo(a, "Net borç") == ("140 mn", "680 mn", "4,9 katı", False)          # borç artışı kötüdür
    assert satir(a, "Kasaya giren") == ("iyi", "9 ayda 90 mn, net kârın %112 kadarı") and satir(a, "9 ay kârı") == ("iyi", "ana işten")
    a = _borc(bakiye(), bakiye(), genel_yonetim=-280, yat_gelir=80, cfo=-30)
    assert satir(a, "9 ay kârı") == ("zayif", "%80 kadarı yatırım gelirinden") and satir(a, "Kasaya giren") == ("zayif", "9 ayda 30 mn nakit çıktı")
    assert satir(a, "Borç yükü") == ("iyi", "yok, nakdi borcundan fazla") and tablo(a, "Net nakit")[:2] == ("100 mn", "100 mn")
    a = _borc(bakiye(), bakiye(), net=-50, vo=-50, fin_gider=-150)
    assert satir(a, "9 ay zararı") == ("zayif", "ana iş kârda, finansman gideri götürdü")
    a = _borc(bakiye(), bakiye(), net=-50, vo=10, yat_gelir=300)                       # vergi kârı zarara çevirmiş
    assert satir(a, "9 ay zararı") == ("zayif", "ana iş kârda, vergi götürdü") and "yatirim" not in [g["konu"] for g in a["eksi"]]
    a = _borc(bakiye(), bakiye(), genel_yonetim=-280, yat_gelir=150)
    assert satir(a, "9 ay kârı")[1] == "yatırım geliri olmasa zarardı"
    assert "9 aylık kârı yatırım geliri olmasa zarardı" in [g["kisa"] for g in a["eksi"]]
    a = _borc(bakiye(2000, 500, uv=100), bakiye(1800, 100, uv=300))
    assert tablo(a, "Net nakit") == ("−200 mn", "400 mn", "borç bitti", True)
    assert tablo(_borc(bakiye(2000, 100, uv=300), bakiye(1800, 100, uv=50)), "Net borç") == ("−50 mn", "200 mn", "borca geçti", False)
    a = _borc(bakiye(), bakiye(), net=-50, vo=-50, genel_yonetim=-350)
    assert satir(a, "9 ay zararı") == ("zayif", "ana işten")


def test_uygun_olmayan_olcu_kisa_satirda_yazar():
    a = _borc(bakiye(2000, 100, uv=500), bakiye(1800, 100, uv=400), "Holding")
    assert satir(a, "Borç yükü") == ("iyi", "özkaynağın %20 kadarı (borç/FAVÖK burada uygun ölçü değil)")
    b = _finans("banka", {"net_faiz": 700, "komisyon": 200, "faaliyet_geliri": 1000, "karsilik": 0})
    assert satir(b, "Gelirin kaynağı") == ("iyi", "%90 kadarı faiz ve komisyondan")
    assert satir(b, "Özkaynak kârlılığı") == ("iyi", "yıllık %40, enflasyon %30")
    assert "uygun ölçü değil" in satir(b, "Borç, nakit akışı")[1]
    assert [t["ad"] for t in b["tablo"]] == ["Net faiz (kâr payı) geliri", "Ücret ve komisyon geliri", "Net kâr"]
    c = _finans("sigorta", {"teknik": 100, "yatirim_aktarilan": 180}, sektor="Sigorta")
    assert satir(c, "Sigortacılık") == ("orta", "80 mn zarar (yatırım geliri hariç)")
    d = _finans("finansman", {"esas_gelir": 900, "esas_kar": 200, "spk_kar": 240}, sektor="Finansman")
    assert satir(d, "Kârın kaynağı") == ("zayif", "%60 kadarı menkul kıymet işlemlerinden")
    e = _borc(bakiye(), bakiye(), "Aracı kurum")
    assert [t["ad"] for t in e["tablo"]] == ["Net kâr"] and "uygun ölçü değil" in satir(e, "Nakit, borç")[1]


def test_bilanco_html_duz_ve_kisa():
    a = analiz(rapor(**IYI), yil(1800))
    h = he.bilanco_html({"analiz": a, "zaman": ZAMAN})
    for parca in (a["sonuc"], "Geçen yıl", "Bu yıl", "Fark", "beklenti verisi yok", "KAP raporu 09.11.2026, son bakış 22.12.2026 11:41"):
        assert parca in h, parca
    assert "<details" not in h and "<button" not in h
    assert all(len(x["metin"]) <= 75 for x in a["satirlar"])


def test_neden_html_uc_satir_sinir_ve_uyari():
    l = [{"konu": str(i), "kisa": f"neden {i} <b>", "uzun": "x"} for i in range(5)]
    h = he.neden_html(l, [], [{"yon": "guclendirir", "olcu": "Net borç/FAVÖK", "simdi": "4,6", "sinir": "3,0 altına inerse"}])
    assert h.count("Neden ") == 5 and "&lt;b&gt;" in h and "Belirgin zayıf yan yok" in h     # 2 başlık + 3 satır
    assert "<td class='iyi'>3,0 altına inerse</td>" in h and ba.NOT in h
    assert "Fikrimi ne değiştirir" not in he.neden_html([], [], []) and "KAP yok" in he.neden_html([], [], [], "KAP yok")


# ---- uygulamadaki iki işlev
@pytest.fixture
def app(monkeypatch):
    import streamlit_app as app
    from src import kap_bilanco, kap_sinyalleri

    app.st.cache_data.clear()
    monkeypatch.setattr(app, "hazir_kayit", lambda ad: None)
    monkeypatch.setattr(app, "hisse_sektoru", lambda kod: "Sanayi")
    monkeypatch.setattr(app, "kap_sinyali", lambda kod: None)
    monkeypatch.setattr(app, "hisse_etiketleri", lambda kod, dt: [])
    monkeypatch.setattr(kap_sinyalleri, "bildirimler", lambda kod, limit=100: [
        {"tarih": datetime.now(), "baslik": "Finansal Rapor", "url": "https://www.kap.org.tr/tr/Bildirim/100001"}])
    monkeypatch.setattr(kap_bilanco, "topla", lambda l, oku: {"no": "1", "tarih": datetime.now(), "son": app._son, "yil": yil(1800), "dokuz": None})
    app.yazi = []
    for ad in ("markdown", "caption", "info"):
        monkeypatch.setattr(app.st, ad, lambda m, **k: app.yazi.append(unescape(m)))
    yield app
    app.st.cache_data.clear()


def _guncel():
    """Süresi geçmemiş son çeyrek raporu (testin çalıştığı güne göre)."""
    b = datetime.now().replace(day=1) - timedelta(days=1)
    while b.month % 3:
        b = b.replace(day=1) - timedelta(days=1)
    return rapor(**IYI, bitis=f"{b:%Y-%m-%d}", ay=b.month)


R = sr.Rapor("AAA", bilanco_maddeleri=[sr.Madde("Kâr ve satışlar", "iyi", "2025 net kâr 2 mr TL (önceki yıl 1 mr TL).")],
             oran_maddeleri=[sr.Madde("F/K", "iyi", "F/K 5, sektör ortalaması 10. Sektöre göre ucuz.")])


def test_uygulama_iki_bolum(app):
    app._son = _guncel()
    app.dosya_neden_bolumu("AAA", R, {"alt": 12.0, "ust": 15.0}, 10.0)
    app.dosya_bilanco_bolumu("AAA", R)
    assert "Ana iş kârı artıyor" in app.yazi[0] and "15,0 üstüne çıkarsa" in app.yazi[0] and "yıllık net kârı" not in app.yazi[0]
    assert "class='sonuc'" in app.yazi[1] and len(app.yazi) == 2


def test_uygulama_eski_bilanco_yorumlanmaz(app):
    app._son = rapor(**IYI, bitis="2024-09-30")
    app.dosya_neden_bolumu("AAA", R, None, None)
    app.dosya_bilanco_bolumu("AAA", R)
    assert "KAP'ta görünmüyor" in app.yazi[0] and "Belirgin güçlü yan yok" in app.yazi[0]
    assert "2024 4. çeyrek bilançosu KAP'ta görünmüyor" in app.yazi[1] and len(app.yazi) == 2


def test_uygulama_kap_kapaliyken_rapor_maddeleri(app, monkeypatch):
    from src import kap_anlasma, kap_sinyalleri

    monkeypatch.setattr(kap_anlasma.time, "sleep", lambda s: None)
    monkeypatch.setattr(kap_sinyalleri, "bildirimler", lambda kod, limit=100: [])
    app.dosya_neden_bolumu("AAA", R, None, None)
    app.dosya_bilanco_bolumu("AAA", R)
    assert "KAP şu an okunamadı" in app.yazi[0] and "Yıllık net kârı artıyor" in app.yazi[0]
    assert "KAP'tan okunamadı" in app.yazi[1] and "Kâr ve satışlar" in app.yazi[2]


def test_kaynakta_kari_siskin_hissede_ucuzluk_neden_yazilmaz(app):
    app._son = _guncel()
    alma, _ = app.dosya_gerekceleri("THYAO", R, None, None, None)
    assert [g["konu"] for g in alma] == ["kar"] and [g["konu"] for g in app.dosya_gerekceleri("AAA", R, None, None, None)[0]] == ["kar", "deger"]
