"""Arayüz duman testi: her sayfa ağ olmadan, hata vermeden açılıyor mu?

Veri çeken tüm fonksiyonlar sahte verilerle değiştirilir. Amaç tanımsız ad (NameError),
yanlış anahtar gibi hataların yayına çıkmadan yakalanması.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

KOK = Path(__file__).resolve().parent.parent
pytest.importorskip("streamlit")


def test_pyflakes_tanimsiz_ad_yok():
    pyflakes_api = pytest.importorskip("pyflakes.api")
    from pyflakes.reporter import Reporter
    import io

    cikti = io.StringIO()
    sayi = 0
    for dosya in ["streamlit_app.py", "src/sirket_raporu.py", "src/portfoy_kayit.py"]:
        sayi += pyflakes_api.checkPath(str(KOK / dosya), Reporter(cikti, cikti))
    assert sayi == 0, cikti.getvalue()


def test_ciplak_ifade_yok():
    """Streamlit, ana dosyada tek başına duran ifadeyi (x if k else y, değişken, demet...) ekrana basar: 24.12.2026'da
    Piyasa'da kod satırı ve DeltaGenerator yardımı göründü. Çağrı ve açıklama metni (docstring) dışında ifade yazılmaz."""
    import ast

    agac = ast.parse((KOK / "streamlit_app.py").read_text(encoding="utf-8"))
    aciklama = {id(n.body[0]) for n in ast.walk(agac)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(n)}
    ciplak = [f"{n.lineno}: {ast.unparse(n)[:80]}" for n in ast.walk(agac) if isinstance(n, ast.Expr)
              and not isinstance(n.value, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)) and id(n) not in aciklama]
    assert not ciplak, ciplak


# Açık repoda raporlar/ yok (gizli depodan iner): testler bu sahte raporlarla çalışır
SAHTE_RAPORLAR = {
    "tarama_2026-12-01.md": "# Haftalık tarama\n\nTHYAO 3,9\n",
    "tarama_2026-12-08.md": "# Haftalık tarama\n\nTHYAO 4,1\n",
    "makro_son.md": "# Makro ve risk durumu\n\nRisk sakin.\n",
    "emtia_son.md": "# Altın, gümüş ve dolar\n\nAltın yatay.\n",
    "portfoy_son.md": "# Portföy durumu\n\nYEREL\n",
    "geri_test_2026-12-08.md": "# Geçmiş veri testi\n\nÖrnek.\n",
}


@pytest.fixture
def sahte_raporlar(tmp_path, monkeypatch):
    import json
    klasor = tmp_path / "raporlar"
    klasor.mkdir()
    for ad, metin in SAHTE_RAPORLAR.items():
        (klasor / ad).write_text(metin, encoding="utf-8")
    # 08.12.2026 18:45 / 01.12.2026 18:40 İstanbul (UTC+3)
    (klasor / "_saatler.json").write_text(json.dumps({"tarama_2026-12-08.md": 1796744700,
                                                      "tarama_2026-12-01.md": 1796139600}), encoding="utf-8")
    monkeypatch.setenv("RAPOR_KLASORU", str(klasor))
    return klasor


@pytest.fixture
def sahte_veri(monkeypatch, sahte_raporlar):
    from src import bilanco, metrikler, sirket_raporu as sr, tarama, veri

    # Açık repodaki sabit takip listesi boş (asıl liste gizli depoda)
    monkeypatch.setattr(tarama, "takip_listesi", lambda *a, **k: ["THYAO", "PGSUS"])

    sys.path.insert(0, str(KOK / "tests"))
    from test_sirket_raporu import BILANCO, GELIR_CEYREK, GELIR_YIL

    semboller = ["THYAO", "PGSUS", "CLEBI"]
    oranlar = pd.DataFrame({"fk": [3.1, 9.5, 12], "pddd": [0.7, 1.8, 4], "fd_favok": [4.2, 6, 9], "roe": [24, 18, 35],
                            "piyasa_degeri": [430000, 73000, 40000], "temettu": [2, 0, 5]}, index=semboller)
    monkeypatch.setattr(sr, "piyasa_oranlari", lambda: oranlar)
    monkeypatch.setattr(sr, "sektorler", lambda: [{"id": "02", "name": "Ulaştırma"}])
    monkeypatch.setattr(sr, "sektor_uyeleri", lambda sid: pd.DataFrame({"symbol": semboller, "name": semboller}))
    monkeypatch.setattr(sr, "mali_tablolar", lambda kod, banka: (BILANCO * 1e8, GELIR_YIL * 1e8, GELIR_CEYREK.abs() * 1e8))
    # Hisse sayfasının temel sekmesi uzun çeyrek geçmişini doğrudan çeker: testte ağa çıkmasın
    monkeypatch.setattr(sr, "uzun_ceyrekler", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("çevrimdışı test")))
    monkeypatch.setattr(metrikler, "topla", lambda kod, endeks=None: {
        "fk": 3.1, "pddd": 0.7, "fd_favok": 4.2, "sektor": "Ulaştırma", "kapanis": 310.5, "ortalama_hacim_tl": 2e9,
        "goreceli_guc_26h": 0.05, "ema40h_ustunde": True, "yillik_oynaklik": 0.35, "hedef_ort": 400.0,
        "hedef_potansiyel": 0.29, "kurum_al": 10, "kurum_tut": 1, "kurum_sat": 0})
    monkeypatch.setattr(veri, "endeks_gecmisi", lambda *a, **k: None)
    monkeypatch.setattr(veri, "fiyat_gecmisi", lambda kod, periyot="5y", onbellek=True: pd.DataFrame(
        {"Open": [300.0, 310.0], "High": [312.0, 315.0], "Low": [298.0, 305.0], "Close": [305.0, 310.5],
         "Volume": [1e6, 1e6]}, index=pd.to_datetime(["2026-12-04", "2026-12-07"])))
    monkeypatch.setattr(bilanco, "topla", lambda kod, tanilama=False, finansal=None: {"kirmizi_bayraklar": []})

    def cevrimdisi(*a, **k):
        raise RuntimeError("çevrimdışı test")

    from src import evren
    monkeypatch.setattr(evren, "evren_verisi", cevrimdisi)
    from src import kap_anlasma
    monkeypatch.setattr(kap_anlasma, "_getir", cevrimdisi)
    from src import gun_hareketleri
    monkeypatch.setattr(gun_hareketleri, "ham", cevrimdisi)
    monkeypatch.setattr(kap_anlasma, "kurlar", lambda *a, **k: {})
    import borsapy as bp

    class CevrimdisiTicker:
        """Testte gerçek ağa çıkılmasın: her veri isteği hemen hata verir."""
        def __init__(self, kod):
            self._symbol = kod

        def __getattr__(self, ad):
            raise RuntimeError("çevrimdışı test")

    monkeypatch.setattr(bp, "Ticker", CevrimdisiTicker)
    monkeypatch.setattr(bp, "Index", CevrimdisiTicker)
    monkeypatch.setattr(bp, "FX", CevrimdisiTicker)
    # Döviz/altın kutuları önce TradingView'e gider; testte ağa çıkmasın, canlidoviz (sahte) yedeğe düşsün
    from src import piyasa as _piyasa

    def _tv_yok(*a, **k):
        raise RuntimeError("çevrimdışı test")
    monkeypatch.setattr(_piyasa, "_tv", _tv_yok)
    # TEFAS (katılım fonu getirisi) ve TÜFE de ağa çıkmasın: GitHub'da TEFAS yavaşken hisse sayfası testleri
    # 60 sn zaman aşımına düşüyordu (09.12.2026)
    monkeypatch.setattr(bp, "Fund", CevrimdisiTicker)
    monkeypatch.setattr(bp, "Inflation", lambda *a, **k: CevrimdisiTicker("TUFE"))
    monkeypatch.setattr(bp, "companies", lambda: pd.DataFrame({"ticker": ["THYAO", "BIMAS"],
                                                               "name": ["TÜRK HAVA YOLLARI A.O.", "BİM BİRLEŞİK MAĞAZALAR A.Ş."]}))
    monkeypatch.setattr(bp, "search_companies", lambda q: pd.DataFrame(columns=["ticker", "name"]))
    for modul, ad, deger in [
        ("src.seviyeler", "analiz", lambda kod: {"fiyat": 310.5, "destekler": [{"seviye": 298.0, "test": 3, "uzaklik": -0.04}],
                                               "direncler": [], "asagi_hedef": 298.0, "asagi_risk": -0.04,
                                               "yukari_hedef": None, "bolge": "Kararsız", "yorum": "test",
                                               "ort50g": 294.07, "ort200g": 304.13, "ort40h": 301.88,
                                               "rsi_haftalik": 48.0}),
        ("src.sektor_durumu", "ozet", lambda kod, kap=True: {"sektor": "Ulaştırma", "endeks": "XULAS",
                                                           "uyarilar": [{"tur": "bilgi", "metin": "test"}],
                                                           "kap": [{"tarih": "07.12.2026", "baslik": "x", "url": "", "etiket": ""}]}),
        ("src.kap_sinyalleri", "bildirimler", lambda kod, limit=100: [
            {"tarih": __import__("datetime").datetime.now() - __import__("datetime").timedelta(hours=2),
             "baslik": "Pay Bazında Devre Kesici Bildirimi", "url": "https://example.com/k1"},
            {"tarih": __import__("datetime").datetime.now() - __import__("datetime").timedelta(days=3),
             "baslik": "Özel Durum Açıklaması (Genel)", "url": "https://example.com/k2"},
            {"tarih": __import__("datetime").datetime.now() - __import__("datetime").timedelta(days=6),
             "baslik": "Pay Geri Alım Programı Kapsamında Gerçekleştirilen İşlemler", "url": "https://example.com/k3"}]),
        ("src.kap_sinyalleri", "hisse", lambda kod: {"kod": kod, "kap_alindi": True, "geri_alim_90g": 2,
                                                    "geri_alim_180g": 3, "geri_alim_son": None, "geri_alim_program": True,
                                                    "tedbir": True, "tedbir_tarih": None, "tedbir_baslik": "test"}),
        ("src.kurum_raporlari", "liste", lambda kod: {"sayfa": "https://example.com", "raporlar": [
            {"kurum": "X", "tarih": (__import__("datetime").datetime.now() - __import__("datetime").timedelta(days=5)).strftime("%d.%m.%Y"), "oneri": "AL", "hedef": 400.0, "link": "https://example.com/r.pdf"}]}),
        ("src.evren", "sektor_haritasi", lambda: {"THYAO": "Ulaştırma", "PGSUS": "Ulaştırma", "BIMAS": "Ticaret"}),
        ("src.sektor_durumu", "_haftalik_endeks", lambda kod: pd.Series([1.0, 1.1, 1.2],
                                                                         index=pd.date_range("2026-11-01", periods=3, freq="W"))),
        ("src.sektor_gelismeleri", "_getir", lambda sorgu, gun: [
            {"baslik": ("BDDK yeni düzenleme duyurdu" if "BDDK" in sorgu or "Merkez" in sorgu else "Havalimanı yolcu rekoru"),
             "link": "https://example.com/h", "kaynak": "Örnek Haber",
             "tarih": __import__("datetime").datetime.now(__import__("datetime").timezone.utc)}]),
        ("src.sektor_gelismeleri", "_oku", lambda url: []),
        # Emtia/makro faktörleri (Yahoo Finance, FRED) ağa çıkmasın: sahte haftalık seriler
        ("src.faktor_ayristirma", "_yf", lambda semboller, donem="2y": {
            s: pd.Series(100 + __import__("numpy").cumsum(__import__("numpy").random.default_rng(i).normal(0, 1, 520)),
                         index=pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=520))
            for i, s in enumerate(semboller)}),
        ("src.faktor_ayristirma", "_fred", lambda kod, yil=3: pd.Series(
            2 + __import__("numpy").cumsum(__import__("numpy").random.default_rng(7).normal(0, 0.02, 520)),
            index=pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=520))),
        # Beklenti takvimi (16.12.2026): PKA raporu ve politika faizi/TÜFE ağa çıkmasın
        ("src.beklentiler", "pka", lambda: {"anket": "2026-12",
                                             "tufe": {"yil_sonu": 29.93, "12_ay": 24.11, "24_ay": 18.58},
                                             "faiz": {"ilk_toplanti": 36.0, "ikinci_toplanti": 36.0,
                                                      "ucuncu_toplanti": 34.82, "yil_sonu": 36.0, "12_ay": 29.23}}),
        ("src.birlesik_strateji", "faiz_ve_tufe", lambda: (0.36, (pd.Timestamp("2026-11-01"), 0.3008))),
        ("src.piyasa", "ozet", lambda: [{"ad": "BIST 100", "deger": 10000.0, "degisim_gun": -0.01}]),
        ("src.kuresel", "topla", lambda: [
            {"ad": "S&P 500 vadeli", "grup": "Küresel", "tur": "fiyat", "deger": 6000.0, "degisim": 0.004,
             "degisim_bp": None, "zaman": __import__("datetime").datetime(2026, 12, 10)},
            {"ad": "ABD 10 yıllık faiz", "grup": "Dolar ve ABD faizi", "tur": "faiz", "deger": 4.12, "degisim": None,
             "degisim_bp": -3.0, "zaman": __import__("datetime").datetime(2026, 12, 10)}]),
        ("src.kap_akisi", "son", lambda gun=3, paylar=None, oncelik=None: [{"kod": "THYAO", "sirket": "THY", "tarih": "07.12.2026",
                                                              "saat": "10:00", "baslik": "x", "ozet": "", "url": "",
                                                              "kategori": "Diğer"}]),
    ]:
        try:
            m = __import__(modul, fromlist=[ad])
            monkeypatch.setattr(m, ad, deger)
        except ImportError:
            pass


# 22.12.2026 öncesinin sayfa adları: açık kalmış oturumlarda yeni sayfaya çevrilir (streamlit_app.ESKI_SAYFALAR).
# Bu dosyadaki testler sayfayı çoğunlukla bu adlarla açar; böylece çeviri de her koşuda sınanır.
SAYFALAR = ["🏠 Özet", "🔎 Hisse", "💱 Emtia ve Döviz", "📋 Tarama", "🏭 Sektör", "📰 Haberler", "📄 Raporlar",
            "🛡️ Düşüşte dayananlar", "💼 Fonlar", "🔔 Bildirimler"]


def _ac(at, **durum):
    """Oturum durumunu (açık satır, alt sayfa…) yazıp yeniden çalıştırır; hata olmamalı."""
    if durum.get("alt_sayfa") and "sayfa" in durum:   # menü değişince alt sayfa sıfırlanır: önce sayfa, sonra alt sayfa
        at.session_state["sayfa"] = durum.pop("sayfa")
        at.run()
    for k, v in durum.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.message + "\n" + "\n".join(e.stack_trace) for e in at.exception]
    return at


def _sayfa_ac(at, eski_ad):
    """Açık oturumda sayfa değiştirir (eski sayfa adıyla)."""
    import streamlit_app as app

    sayfa, alt = app.ESKI_SAYFALAR[eski_ad]
    _ac(at, sayfa=sayfa, alt_sayfa=alt)


def _hisse_uygulamasi(kod="THYAO"):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sorgu_kodu"] = kod
    return _ac(at, sayfa="Hisse")


def test_yedi_sayfa_ve_digerin_parcalari(sahte_veri):
    """22.12.2026 açık düzen: menüde yedi sayfa; yalnız Diğer'de parça seçimi var, içerik açık gelir."""
    from streamlit.testing.v1 import AppTest
    import streamlit_app as app

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    _ac(at)
    assert list(at.button_group(key="sayfa").options) == ["Bugün", "Hisse", "Listeler", "Piyasa", "Emtia", "Fonlar",
                                                         "Diğer"]
    _ac(at, sayfa="Diğer")
    assert at.session_state["alt_sayfa"] == "raporlar"
    for alt in app.DIGER:
        at.pills(key="diger_secim").set_value(alt).run()
        assert not at.exception, (alt, [e.message + "\n" + "\n".join(e.stack_trace) for e in at.exception])
        assert at.session_state["alt_sayfa"] == alt and at.query_params["b"] in (alt, [alt])
    # Başka sayfadayken alt sayfa adrese yazılmaz
    _ac(at, sayfa="Fonlar")
    assert "b" not in at.query_params and at.query_params["s"] in ("fonlar", ["fonlar"])
    assert all(a in app.TASINAN or a in app.DIGER for a in ("takip", "sepet", "dayananlar", "hareketler", "tarama", "piyasa",
                                                            "emtia", "fonlar", "sektor", "haberler", "raporlar", "veri"))


def test_eski_baglantilar_yeni_sayfayi_acar(sahte_veri):
    from streamlit.testing.v1 import AppTest

    for (s, b), (sayfa, alt) in {("fonlar", None): ("Fonlar", None), ("tarama", None): ("Listeler", None),
                                 ("ozet", None): ("Bugün", None), ("dayananlar", None): ("Listeler", None),
                                 ("yok", None): ("Bugün", None), ("emtia", None): ("Emtia", None),
                                 ("diger", "fonlar"): ("Fonlar", None), ("diger", "piyasa"): ("Piyasa", None), ("diger", "emtia"): ("Emtia", None),
                                 ("listeler", "sepet"): ("Bugün", None), ("listeler", "takip"): ("Listeler", None),
                                 ("diger", "veri"): ("Diğer", "veri")}.items():
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        at.query_params["s"] = s
        if b:
            at.query_params["b"] = b
        _ac(at)
        assert (at.session_state["sayfa"], at.session_state["alt_sayfa"]) == (sayfa, alt), (s, b)
        assert "`None`" not in [m.value for m in at.markdown]   # Streamlit boş sonucu sayfaya basmasın
    # Açık kalmış oturum: ilk sade düzenin alt sayfası
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"], at.session_state["alt_sayfa"] = "Diğer", "emtia"
    _ac(at)
    assert at.session_state["sayfa"] == "Emtia"


def test_hisse_sayfasi_acik_ve_sirali(sahte_veri):
    """Her şey açık: önce puan ve sonuç, sonra gerekçeler, bilanço, fiyat, haberler; en sonda diğer oranlar. Sekme yok,
    açıklama içinde seçim düğmesi yok."""
    at = _hisse_uygulamasi()
    metin = _sayfa_metni(at)
    sira = [m.value for m in at.markdown if m.value.startswith("<div class='bolum'")]
    adlar = [__import__("re").sub(r"<small>.*?</small>|<[^>]+>", "", x) for x in sira]
    beklenen = ["Neden alınır", "Neden alınmaz", "Bilanço", "Fiyat ve seviyeler", "Haberler ve KAP", "Neden düştü / yükseldi",
                "Kurum tahminleri", "Sektör", "Şirket ne iş yapıyor", "Diğer oranlar"]
    assert [a for a in adlar if a in beklenen] == beklenen
    assert metin.index("class='puan'") < metin.index("Neden alınır")
    assert "Borsa tedbiri (VBTS) var" in metin and "Kendi payını geri alıyor (son 90 günde 2 bildirim)" in metin
    assert not at.tabs and not any(e.pills or e.segmented_control for e in at.expander)
    assert metin.count("Borsa tedbiri (VBTS)") == 1   # uyarının tek yeri


def test_gerekceler_mevcut_maddelerden(monkeypatch):
    """Analist yokken rapordaki hazır maddeler; kaynağın kârı şişirdiği hissede F/K ucuzluğu gerekçe yazılmaz."""
    import streamlit_app as app
    from src import sirket_raporu as sr

    monkeypatch.setattr(app, "kap_sinyali", lambda kod: None)
    monkeypatch.setattr(app, "hisse_etiketleri", lambda kod, dt: [])
    M = sr.Madde
    kisa = lambda *a: tuple([g["kisa"] for g in l] for l in app.dosya_gerekceleri(*a))  # noqa: E731
    r = sr.Rapor("AAA", karar=("uygun", ""), bilanco_maddeleri=[
        M("Borç durumu", "zayif", "x; borç yükü yüksek."), M("Kâr ve satışlar", "iyi", "2025 net kâr 2 mr TL (önceki yıl 1 mr TL).")],
        oran_maddeleri=[M("F/K", "zayif", "F/K 20, sektör ortalaması 10. Sektöre göre %100 daha pahalı."), M("PD/DD", "orta", "x")])
    assert kisa("AAA", r) == (["yıllık net kârı artıyor"], ["borç yükü yüksek", "F/K sektörüne göre yüksek"])
    assert kisa("THYAO", r)[1] == ["borç yükü yüksek"]
    assert kisa("AAA", r, {"durum": "eski"}) == ([], [])          # süresi geçmiş bilançodan gerekçe yok
    r.karar = ("elendi", "Ön filtreden geçemedi: düşük hacim.")
    assert kisa("AAA", r)[1][0] == "düşük hacim"
    monkeypatch.setattr(app, "hisse_etiketleri", lambda kod, dt: [{"etiket": "Düşen bıçak"}])
    monkeypatch.setattr(app, "kap_sinyali", lambda kod: {"tedbir": True, "tedbir_baslik": "Açığa satış yasağı"})
    assert kisa("AAA", sr.Rapor("AAA"))[1] == ["borsa tedbiri (VBTS) var: Açığa satış yasağı",
                                                "düşen bıçak: fiyatı ve kârı birlikte geriliyor"]


def _sahte_bilanco(monkeypatch, bitis=None):
    """KAP raporu yerine elle kurulmuş, süresi geçmemiş bilanço."""
    from datetime import date, datetime, timedelta
    import streamlit as st
    from src import kap_bilanco as kb
    from test_bilanco_analisti import IYI, akim, bakiye, rapor

    if bitis is None:   # testin çalıştığı günden önceki son çeyrek
        b = date.today().replace(day=1) - timedelta(days=1)
        while b.month % 3:
            b = b.replace(day=1) - timedelta(days=1)
        bitis = b.isoformat()
    ay = int(bitis[5:7])
    son = rapor(**IYI, c=IYI["kum"] if ay == 3 else akim(1000, 300, 120, 150, genel_yonetim=-90),
                c0=akim(800, 200, 90, 110, genel_yonetim=-90), bil=bakiye(2000, 100, uv=2000), ay=ay, bitis=bitis)
    y = rapor(IYI["kum"], IYI["kum0"], bil=bakiye(1500), ay=12, bitis=f"{int(bitis[:4]) - 1}-12-31")
    monkeypatch.setattr(kb, "topla", lambda *a, **kw: {"no": "1", "tarih": datetime.now() - timedelta(days=9), "son": son,
                                                      "yil": y, "dokuz": None})
    st.cache_data.clear()


def test_hisse_sayfasinda_bilanco_analisti(sahte_veri, monkeypatch):
    """Sonuç cümlesi, tablo, kısa satırlar ve sınırlar açıkta; analistin anlattığı eski maddeler ikinci kez yok."""
    import streamlit as st
    from src import bilanco_analisti as ba

    _sahte_bilanco(monkeypatch)
    metin = _sayfa_metni(_hisse_uygulamasi())
    for parca in ("**Ana iş kârı artıyor", "Fikrimi ne değiştirir", "Net borç (yıl sonuna göre)", "beklenti verisi yok",
                  "ayda kasaya giren" if "ayda kasaya giren" in metin else "Yıllık kasaya giren", "Borsa tedbiri (VBTS) var", ba.NOT):
        assert metin.count(parca) == 1, (parca, metin.count(parca))
    assert "<b>Kâr ve satışlar</b>" not in metin and "Satış ve kâr son 4 çeyreğin toplamı" not in metin
    st.cache_data.clear()


def test_hisse_sayfasinda_borcun_kaynagi(sahte_veri, monkeypatch):
    """Borcun kaynağı ve yatırım açıkta; borç rakamı Bilanço'da ikinci kez yazmaz."""
    import streamlit as st
    from src import borc_kaynagi as bk, kap_bilanco as kb
    from test_borc_kaynagi import NETAS

    _sahte_bilanco(monkeypatch)
    k = kb.topla()
    for o in (k["son"], k["yil"]):
        o["nakit_akis"] = NETAS["son"]["nakit_akis"]
        o["ek"] = NETAS["son"]["ek"]
    monkeypatch.setattr(kb, "topla", lambda *a, **kw: k)
    metin = _sayfa_metni(_hisse_uygulamasi())
    for parca in ("Borcun kaynağı<", "Yatırımın durumu<", "Kasadan geçmeyen<", "<td>Borç yükü<", bk.TABLO_NOTU):
        assert metin.count(parca) == 1, (parca, metin.count(parca))
    assert metin.count("Bir yıl içinde ödenecek") + metin.count("Bir yılda ödeyeceği") == 1        # aynı rakam iki yerde yazmaz
    assert "Net borç (yıl sonuna göre)" not in metin
    st.cache_data.clear()


def test_hisse_sayfasinda_ortaga_verdigi_ve_istedigi(sahte_veri, monkeypatch):
    """Borçtan sonra tek bölüm; süren bedelli hem burada hem "Neden alınmaz"ın ilk satırında. Bilanço okunamasa da çizilir."""
    import streamlit as st
    from src import ortak_para as op
    from test_ortak_para import BUGUN, TARIHSIZ, _sonuc, _surec

    _sahte_bilanco(monkeypatch)
    s = _sonuc(bekleyen=op.bekleyen(TARIHSIZ, [_surec()], BUGUN), isaret=None, verdi=2e9, temettu={"tl": 2e9, "kez": 3})
    monkeypatch.setattr(op, "hesapla", lambda *a, **k: s)
    metin = _sayfa_metni(_hisse_uygulamasi())
    y = op.yazi(s)
    for parca in ("Ortağına ne verdi, ne istedi<", f"<b class='dusus'>{y['yargi']}</b>", y["ek"], "3&nbsp;kez,&nbsp;2,0&nbsp;mr"):
        assert metin.count(parca) == 1, (parca, metin.count(parca))
    alinmaz = metin[metin.index("Neden alınmaz<"):]
    assert "bedelli sermaye artırımına hazırlanıyor" in alinmaz.split("</div>")[1].lower() + alinmaz.split("</div>")[0].lower() + alinmaz[:600].lower()
    st.cache_data.clear()
    s2 = _sonuc(isaret=["vade", "gecmis"], istedi=1e9, bedelli={"tl": 1e9, "kez": 1, "son": "2025-01-01"})
    monkeypatch.setattr(op, "hesapla", lambda *a, **k: s2)
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert metin.count("Bedelli ihtimali ortalamadan yüksek:") == 1 and "hazırlanıyor" not in metin
    st.cache_data.clear()


def test_hisse_sayfasinda_toparlanma(sahte_veri, monkeypatch):
    """Kâr ve borç düzeliyor mu: "Fikrimi ne değiştirir" altında bir kez; düzelen marj satırı yinelenmez."""
    import streamlit as st
    from src import kap_bilanco as kb, toparlanma as tp

    _sahte_bilanco(monkeypatch)
    son = kb.topla()["son"]
    kayit = {"c": {"THYAO": {tp.once(son["bitis"], 3): {"a": 1e9, "a0": 2e9, "t": True, "b": 1.0}, tp.once(son["bitis"], 12): {"a": 1, "a0": 1, "t": True, "b": 1e9}}}}
    monkeypatch.setattr(tp, "oku", lambda *a, **k: kayit)
    metin = _sayfa_metni(_hisse_uygulamasi())
    for parca in ("Fikrimi ne değiştirir<", "<th>Oldu mu</th>", "<td>Ana iş kârı, iki çeyrek üst üste (geçen yıla göre)</td>", "<td>Net borç, bir yıl öncesine göre</td>"):
        assert metin.count(parca) == 1, (parca, metin.count(parca))
    assert metin.index("Neden alınmaz<") < metin.index("<th>Oldu mu</th>") < metin.index("Yıllık özkaynak" if "Yıllık özkaynak" in metin else "beklenti verisi yok")
    st.cache_data.clear()


def test_hisse_sayfasinda_dolar_fiyati(sahte_veri, monkeypatch):
    """Uzun dolar grafiği fiyattan sonra, alım nedeni olmadığı yazar; veri gelmezse kısa not."""
    import streamlit as st
    from src import dolar_fiyat as df_

    st.cache_data.clear()
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert metin.count("Uzun fiyat geçmişi ya da kur şu an alınamadı") == 1
    gun = pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=1300)
    monkeypatch.setattr(df_, "fiyat", lambda kod: pd.DataFrame({"Close": [100.0] * 1000 + [50.0] * 300}, index=gun))
    monkeypatch.setattr(df_, "kur", lambda: pd.Series(40.0, gun))
    st.cache_data.clear()
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert metin.count("1,25 &#36;. Dolarda kendi geçmişine göre düşük.") == 1 and metin.count("Dolarda ucuz olması alım nedeni değildir") == 1
    assert metin.index("Fiyat ve seviyeler<") < metin.index("Dolar fiyatı<") < metin.index("Haberler ve KAP<")
    st.cache_data.clear()


def test_hisse_sayfasinda_fiyatin_bekledigi_buyume(sahte_veri, monkeypatch):
    """Borçtan sonra, fiyattan önce: cümle, aralık ve gerçekleşen birer kez; sayı verilmeyen hissede yalnız neden."""
    import streamlit as st
    from src import fiyat_buyume as fb

    _sahte_bilanco(monkeypatch)
    s = {"neden": "", "alt": .082, "ust": .167, "sinif": fb.HIZLI, "yan": .4,
         "ger": {"net": 5e9, "neden": "", "kar": .02, "kar2": .01, "satis": .03, "net22": 4e9, "net23": 6e9}}
    monkeypatch.setattr(fb, "hesapla", lambda *a: s)
    metin = _sayfa_metni(_hisse_uygulamasi())
    y = fb.yazi(s)
    for parca in ("Fiyatın beklediği büyüme<", y["yargi"], y["ek"], y["satirlar"][0][1], *y["notlar"], fb.UYARI):
        assert metin.count(parca) == 1, (parca, metin.count(parca))
    assert "<b class='uyarirenk'>" + y["yargi"] in metin
    st.cache_data.clear()
    monkeypatch.setattr(fb, "hesapla", lambda *a: {"neden": "şirket zararda"})
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert metin.count("Hesaplanmadı: şirket zararda.") == 1 and "Fiyatın istediği, en az" not in metin and fb.UYARI not in metin
    st.cache_data.clear()


def test_sektor_tablosunda_ozkaynagi_eksi_hisse(sahte_veri):
    """PD/DD −20,17 ve ROE %31 yerine "özkaynak eksi" (NETAS, 28.12.2026)."""
    app = _uygulama_modulu() if "_uygulama_modulu" in globals() else __import__("streamlit_app")
    t = pd.DataFrame({"PD/DD": [-20.17, 1.5], "ROE %": [31.03, 9.0]}, index=["NETAS", "LOGO"])
    h = app.sektor_bicimi(t, {"PD/DD": "{:,.2f}", "ROE %": "{:,.2f}"}, lambda s: [""] * len(s)).to_html()
    assert h.count("özkaynak eksi") == 2 and "-20.17" not in h and "31.03" not in h and "1.50" in h and "9.00" in h


def test_eski_ya_da_okunamayan_bilanco_yorumlanmaz(sahte_veri, monkeypatch):
    import streamlit as st
    from src import kap_anlasma, kap_sinyalleri

    _sahte_bilanco(monkeypatch, "2024-09-30")
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert "2024 4. çeyrek bilançosu KAP'ta görünmüyor" in metin and "kasaya giren" not in metin and "<b>Kâr ve satışlar</b>" not in metin
    monkeypatch.setattr(kap_sinyalleri, "bildirimler", lambda kod, limit=100: [])   # KAP'a ulaşılamadı
    monkeypatch.setattr(kap_anlasma.time, "sleep", lambda s: None)
    st.cache_data.clear()
    metin = _sayfa_metni(_hisse_uygulamasi())
    assert "nedenler günlük rapordan" in metin and "yorum yazılmadı" in metin and "<b>Kâr ve satışlar</b>" in metin
    assert "Satış ve kâr son 4 çeyreğin toplamı" in metin or "Çeyreklik mali tablolar alınamadı" in metin
    st.cache_data.clear()


def test_fark_ve_kisa_tutar_yazimi():
    """Renk tek başına anlam taşımaz: artı ve eksi hep yazar; işaret değiştiren kârda yüzde verilmez."""
    import streamlit_app as app

    assert app.fark_metni(0.0123) == "+%1,2" and app.fark_metni(-0.004) == "−%0,4" and app.fark_metni(0.0) == "%0,0"
    assert app.fark_metni(None) == "–" and app.fark_metni(float("nan")) == "–"
    assert "artis" in app.fark_html(0.1) and "dusus" in app.fark_html(-0.1) and "dusus" in app.fark_html(0.1, ters=True)
    assert app._kisa_tl(40.12e9) == "40,1 mr" and app._kisa_tl(-512.4e6) == "−512 mn" and app._kisa_tl(None) == "–"
    assert "kâra geçti" in app._yillik_fark(-5, 3) and "zarara geçti" in app._yillik_fark(5, -3)
    assert "zarar azaldı" in app._yillik_fark(-5, -3) and "+%25" in app._yillik_fark(4, 5)
    assert "artis" in app._yillik_fark(5, 4, ters=True) and "azaldı" in app._yillik_fark(5, -4, ters=True)   # net borç
    assert app._yillik_fark(None, 4) == "–"


def test_adil_cubugu_uclarda_tasmaz():
    import re
    import streamlit_app as app

    for alt, ust, fiyat in ((48.2, 61.3, 52.4), (5.85, 9.5, 41.0), (100, 101, 60), (10, 12, None)):
        h = app.adil_cubugu(alt, ust, fiyat)
        yerler = [float(x) for x in re.findall(r"left:([\d.]+)%", h)]
        assert all(0 <= y <= 100 for y in yerler), (alt, ust, fiyat, yerler)
        assert ("fiyat " in h.split("aria-label")[1].split(">", 1)[1]) == bool(fiyat)


def test_adil_cubugu_hisse_fiyatini_tl_yazar():
    import streamlit_app as app

    h = app.adil_cubugu(108.0, 185.0, 166.7)
    assert "mn" not in h and "108" in h and "185" in h and "fiyat 16" in h


def test_bilanco_karsilastirma_gecen_yil_ayni_donem():
    import streamlit_app as app
    from tests.test_temel_ozet import _bilanco, _gelir

    satir, donem = app.bilanco_karsilastirma({"gelir": _gelir() * 1e9, "bilanco": _bilanco() * 1e9}, False)
    d = {x[0]: x[1:] for x in satir}
    assert donem == "2026Q3"
    assert "460 mr" in d["Satışlar"][1]          # 130 + 120 + 110 + 100
    assert d["Net nakit"][1] == "<b>50,0 mr</b>" and d["Özkaynak"][0] == "380 mr" and "+%32" in d["Özkaynak"][2]
    borclu = app.bilanco_karsilastirma({"gelir": None, "bilanco": _bilanco(400.0) * 1e9}, False)[0]
    assert ["Net borç", "250 mr", "<b>250 mr</b>"] in [x[:3] for x in borclu]
    yeni_halka_acik = _bilanco() * 1e9                      # BETAE: geçen yılın sütunu sıfır geliyor, "0" değil boş yazılır
    yeni_halka_acik.iloc[:, 4:] = 0.0
    assert {x[1] for x in app.bilanco_karsilastirma({"gelir": None, "bilanco": yeni_halka_acik}, False)[0]} == {"–"}
    assert app.bilanco_karsilastirma({"gelir": None, "bilanco": None}, False) == ([], "")


def test_bugun_veri_uyarisi_yalniz_sorun_varsa(sahte_veri, monkeypatch):
    from datetime import date
    import streamlit as st
    from src import veri_sagligi as vs
    from streamlit.testing.v1 import AppTest

    d = [{"ad": "Fonlar", "tarih": date(2026, 12, 21), "gun": 1, "durum": "güncel", "siklik": "x"},
         {"ad": "Faiz (EVDS)", "tarih": date(2026, 11, 1), "gun": 51, "durum": "gecikti", "siklik": "x"}]
    for kayit, var in ((d, True), (d[:1], False)):
        monkeypatch.setattr(vs, "durum", lambda *a, _k=kayit, **k: _k)
        st.cache_data.clear()
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        _ac(at)
        uyari = [b for b in at.button if b.key == "satir_dugme_uyari_veri"]
        assert bool(uyari) == var
        if var:
            assert "Faiz (EVDS) güncel değil" in uyari[0].label
            uyari[0].click().run()
            assert at.session_state["alt_sayfa"] == "veri" and "<th>Kaynak</th>" in _sayfa_metni(at)
    st.cache_data.clear()


@pytest.mark.parametrize("sayfa", SAYFALAR)
def test_sayfa_hatasiz_acilir(sahte_veri, sayfa):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = sayfa
    if sayfa == "🔎 Hisse":
        at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message + "\n" + "\n".join(e.stack_trace) for e in at.exception]
    surum = [c.value for c in at.caption if c.value.startswith("Sürüm ")]
    assert surum and "son güncelleme" in surum[-1] and "(İstanbul)" in surum[-1], surum


@pytest.mark.parametrize("uyari", [False, True])
def test_kaynak_notu_butun_sayfalarda_duz_metin(sahte_veri, monkeypatch, uyari):
    """Merkez Bankası okunamazken not çıkan sayfalar: yalnız not görünür, kod ya da yardım metni düşmez."""
    import streamlit as st
    import streamlit_app as app
    from src import birlesik_strateji, resmi_veri
    from streamlit.testing.v1 import AppTest

    st.cache_data.clear()
    monkeypatch.setattr(resmi_veri, "ekran_notu", lambda *a, **k: ("KAYNAK NOTU denemesi", uyari))
    monkeypatch.setattr(birlesik_strateji, "_reel_faiz", lambda *a, **k: 0.059)
    goren = set()
    yerler = [(s, None) for s in ("Bugün", "Hisse", "Listeler", "Piyasa", "Emtia", "Fonlar")] + [("Diğer", a) for a in app.DIGER]
    for sayfa, alt in yerler:
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        if sayfa == "Hisse":
            at.session_state["sorgu_kodu"] = "THYAO"
        _ac(at, sayfa=sayfa, **({"alt_sayfa": alt} if alt else {}))
        assert not [e for e in at._tree if e.type in ("help_info", "doc_string")], (sayfa, alt)   # yeni ve eski Streamlit adı
        if any("KAYNAK NOTU" in str(e.value) for e in list(at.markdown) + list(at.caption)):
            goren.add(sayfa)
    assert {"Bugün", "Piyasa"} <= goren, goren
    st.cache_data.clear()


@pytest.fixture
def kriter_listesi_sahte(monkeypatch):
    """Son tüm BIST taramasında kriterlere uyan hisseler (takip listesi artık yalnız buradan gelir)."""
    import datetime as dt

    from src import canli_takip

    df = pd.DataFrame({"kod": ["THYAO", "ASELS"], "bolum": ["BIST 100"] * 2, "skor": [4.0, 3.8], "kapanis": [300, 150]})
    monkeypatch.setattr(canli_takip, "listeler", lambda *a, **k: {dt.date(2026, 12, 8): df})
    import streamlit as st
    st.cache_data.clear()


def test_tarama_dugmesi(sahte_veri, kriter_listesi_sahte):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=120)
    at.session_state["sayfa"] = "📋 Tarama"
    at.run()
    next(b for b in at.button if "Takip listesini tara" in b.label).click().run()
    assert not at.exception, [e.message for e in at.exception]
    df, _ = at.session_state["tarama_sonucu"]
    assert "etiket" in df and "etiket_aciklama" in df  # bilgi etiketleri (skora girmez)


def test_hisse_sayfasi_teknik_durum(sahte_veri):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "Alım bölgesi mi?" in metin
    assert "Net değil" in metin
    assert "<td>Destek</td><td><b>298,00</b></td><td>−%4</td>" in metin
    # Kurallı giriş zamanı kartı: endeks verisi yokken piyasa yönü bilinmiyor, hisse 40h ortalamanın üstünde
    assert "Giriş koşulları sağlanıyor. Bölge 298,00" in metin and "Giriş bölgesi 298.00" in metin
    assert "osilatör sayımı" in metin
    assert "50 gün 294.07" in metin
    metin = _sayfa_metni(at)
    assert "Ortalama hedef</td><td><b>400,00</b>" in metin and "Aracı kurum analizleri" in metin

def _sayfa_metni(at) -> str:
    return "\n".join([m.value for m in at.markdown] + [str(c.value) for c in at.caption]
                     + [str(h.value) for h in at.subheader])


class _SahteDepo:
    """Bellekte GitHub: yol -> pozisyon listesi. Her kullanıcının dosyası ayrı mı, onu sınar."""
    dosyalar: dict = {}

    def __init__(self, token, repo, dal="main", yol="portfoy/pozisyonlar.yaml"):
        self.yol = yol

    def oku(self):
        return list(self.dosyalar.get(self.yol, [])), "sha"

    def yaz(self, pozisyonlar, sha, mesaj):
        self.dosyalar[self.yol] = list(pozisyonlar)
        return "sha"

    def ham_oku(self):
        v = self.dosyalar.get(self.yol)
        if isinstance(v, list):  # favoriler listesi
            return "favoriler: [" + ", ".join(v) + "]", "sha"
        return v, "sha"

    def ham_yaz(self, metin, sha, mesaj):
        self.dosyalar[self.yol] = metin
        return "sha"


def _poz(kod):
    return [{"kod": kod, "adet": 7, "maliyet": 12.5, "tarih": "2026-12-01", "not": ""}]


def _giris(monkeypatch, eposta):
    import streamlit as st
    monkeypatch.setattr(st, "user", {"is_logged_in": bool(eposta), "email": eposta})


GOOGLE_AUTH = {"redirect_uri": "https://x/oauth2callback", "cookie_secret": "a", "client_id": "b",
               "client_secret": "c", "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration"}


def _uygulama(sayfa, sahip="sahip@example.com", token=True, google=True):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    if google:
        at.secrets["auth"] = GOOGLE_AUTH
    at.secrets["SAHIP_EPOSTA"] = sahip
    if token:
        at.secrets["GITHUB_TOKEN"] = "sahte"
    at.session_state["sayfa"] = sayfa
    return at


@pytest.fixture
def depo(monkeypatch):
    from src import portfoy_kayit as pk
    _SahteDepo.dosyalar = {pk.YOL: _poz("ZZZZ"), pk.FAVORI_YOL: ["YYYY"]}
    monkeypatch.setattr(pk, "GitHubDeposu", _SahteDepo)
    monkeypatch.setattr(pk, "yerel_oku", lambda: _poz("ZZZZ"))
    monkeypatch.setattr(pk, "favori_yerel_oku", lambda: ["YYYY"])
    return _SahteDepo.dosyalar


def test_giris_yapmayan_sahibin_verisini_gormez(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, None)
    at = _uygulama("🏠 Özet")
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert not at.exception
    assert any("Google ile giriş" in b.label for b in at.button)
    assert "YYYY" not in _sayfa_metni(at) and not any("YYYY" in b.label for b in at.button)
    _sayfa_ac(at, "📄 Raporlar")
    at.run()
    assert not at.exception
    secenekler = [o for p in at.pills for o in p.options]
    assert secenekler and not any("Portföy" in str(o) for o in secenekler)


def test_sahip_google_girisiyle_kendi_favorilerini_gorur(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, "Sahip@Example.com")  # büyük/küçük harf fark etmez
    at = _uygulama("🏠 Özet")
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert not at.exception and any("YYYY" in b.label for b in at.button)




def test_kisisel_repo_ayarliysa_favoriler_gizli_repodan(sahte_veri, depo, monkeypatch):
    """Açık repoda kişisel dosyalar ayrı gizli repoda durur: uygulama oraya yazar, raporu oradan okur."""
    from src import portfoy_kayit as pk, sirket_raporu as sr

    asil = sr.ayarlari_oku()
    ayar = {**asil, "github": {**asil["github"], "kisisel_repo": "ornek/kisisel", "kisisel_dal": "ana"}}
    monkeypatch.setattr(sr, "ayarlari_oku", lambda *a, **k: ayar)
    repolar = []

    class _Kayitci(_SahteDepo):
        def __init__(self, token, repo, dal="main", yol=pk.YOL):
            super().__init__(token, repo, dal, yol)
            repolar.append((repo, dal, yol))

    monkeypatch.setattr(pk, "GitHubDeposu", _Kayitci)
    depo["raporlar/portfoy_son.md"] = "# Portföy durumu\n\nGIZLIRAPOR\n"
    _giris(monkeypatch, "sahip@example.com")
    at = _uygulama("🏠 Özet")
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert not at.exception and any("YYYY" in b.label for b in at.button)
    assert repolar and all(r[:2] == ("ornek/kisisel", "ana") for r in repolar)
    _sayfa_ac(at, "📄 Raporlar")
    at.run()
    assert not at.exception
    # Portföy uygulamadan kaldırıldı: sahip de portföy raporunu görmez
    assert not any("Portföy" in str(o) for p in at.pills for o in p.options) and "GIZLIRAPOR" not in _sayfa_metni(at)

    # misafir gizli repodaki raporu görmez
    _giris(monkeypatch, "b@example.com")
    at = _uygulama("📄 Raporlar")
    at.run()
    assert not at.exception
    assert not any("Portföy" in str(o) for p in at.pills for o in p.options)
    import streamlit as st
    st.cache_data.clear()  # önbelleğe giren sahte sonuçlar sonraki testlere taşınmasın


def test_sahip_epostasi_tanimsizsa_kimse_sahip_degil(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, "sahip@example.com")
    at = _uygulama("🏠 Özet", sahip="")
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert not at.exception and not any("YYYY" in b.label for b in at.button)


def test_ayni_tarayicida_kullanici_degisince_eski_veri_kalmaz(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, "sahip@example.com")
    at = _uygulama("🏠 Özet")
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert any("YYYY" in b.label for b in at.button)
    _giris(monkeypatch, "b@example.com")
    at.run()
    assert not any("YYYY" in b.label for b in at.button)






def test_sektor_notu_eklenir_hisse_sayfasinda_gorunur_ve_kisiye_ozel(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, "a@example.com")
    at = _uygulama("🏭 Sektör")
    at.run()
    assert not at.exception, [e.message + "\n".join(e.stack_trace) for e in at.exception]
    at.selectbox(key="sektor_secim").set_value("Ulaştırma").run()
    at.text_area[0].input("Yolcu sayısı rekor kırdı")
    next(b for b in at.button if b.label == "Kaydet").click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert "Yolcu sayısı rekor kırdı" in _sayfa_metni(at)
    yol = next(y for y in depo if y.endswith("sektor_notlari.yaml"))
    assert "kullanicilar" in yol

    # Aynı kişi hisse sayfasında THYAO'nun sektör notunu görür
    _sayfa_ac(at, "🔎 Hisse")
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception
    assert "Yolcu sayısı rekor kırdı" in _sayfa_metni(at)

    # Başka kullanıcı ve sahip görmez
    for eposta in ("b@example.com", "sahip@example.com"):
        _giris(monkeypatch, eposta)
        at = _uygulama("🏭 Sektör")
        at.run()
        at.selectbox(key="sektor_secim").set_value("Ulaştırma").run()
        assert not at.exception and "Yolcu sayısı rekor kırdı" not in _sayfa_metni(at)


def test_sektor_notu_silinir(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, "a@example.com")
    at = _uygulama("🏭 Sektör")
    at.run()
    at.selectbox(key="sektor_secim").set_value("Banka").run()
    at.text_area[0].input("Faiz indirimi")
    next(b for b in at.button if b.label == "Kaydet").click().run()
    assert "Faiz indirimi" in _sayfa_metni(at)
    at.button(key="not_sil_0").click().run()
    assert not at.exception and "Faiz indirimi" not in _sayfa_metni(at)


def test_rapor_yenile_dugmeleri_yalnizca_sahipte_ve_calisirken_kapali(sahte_veri, depo, monkeypatch):
    import urllib.request, json, io

    cagrilar = []

    class Yanit(io.BytesIO):
        def __init__(self, durum, veri):
            super().__init__(json.dumps(veri).encode() if veri is not None else b"")
            self.status = durum

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def sahte_urlopen(istek, timeout=20):
        cagrilar.append((istek.get_method(), istek.full_url))
        if istek.get_method() == "POST":
            return Yanit(204, None)
        durum = "in_progress" if "haftalik.yml" in istek.full_url else "completed"
        return Yanit(200, {"workflow_runs": [{"status": durum, "conclusion": "success" if durum == "completed" else None,
                                               "created_at": "2026-12-08T07:00:00Z", "html_url": "https://x"}]})

    monkeypatch.setattr(urllib.request, "urlopen", sahte_urlopen)

    _giris(monkeypatch, "b@example.com")  # sahip değil
    at = _uygulama("📄 Raporlar")
    at.run()
    assert not at.exception and not any(b.label == "Şimdi yenile" for b in at.button)

    _giris(monkeypatch, "sahip@example.com")
    at = _uygulama("📄 Raporlar")
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.button(key="yenile_haftalik.yml").disabled  # tarama çalışıyor: üst üste basılmaz
    assert not at.button(key="yenile_makro.yml").disabled
    at.button(key="yenile_makro.yml").click().run()
    assert ("POST", "https://api.github.com/repos/mhs89/veri-paneli/actions/workflows/makro.yml/dispatches") in cagrilar
    assert any("başlatıldı" in s.value for s in at.success)


def test_google_girisi_kurulmadan_tek_kisilik_mod_favoriler_gorunur(sahte_veri, depo, monkeypatch):
    """[auth] yokken uygulama tek kişilik: sahibin favorileri görünür, giriş düğmesi yok."""
    _giris(monkeypatch, None)
    at = _uygulama("🏠 Özet", google=False)
    at.session_state["bugun_acik"] = "takip"
    at.run()
    assert not at.exception
    assert not any("Google ile giriş" in b.label for b in at.button)
    assert any("YYYY" in b.label for b in at.button)


def test_sektor_gelismeleri_otomatik_gelir(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, None)
    at = _uygulama("🏭 Sektör", google=False)
    at.run()
    at.selectbox(key="sektor_secim").set_value("Ulaştırma").run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "Gelişmeler" in metin and "Havalimanı yolcu rekoru" in metin  # haber
    assert "BDDK yeni düzenleme duyurdu" in metin  # düzenleyici (TCMB araması)
    assert "THYAO: x" in metin  # KAP
    next(b for b in at.button if "Kurum hedef" in b.label).click().run()
    assert not at.exception and "hedef 400" in _sayfa_metni(at)


def test_sektor_hisse_secimi_hisse_sayfasini_acar(sahte_veri, depo, monkeypatch):
    _giris(monkeypatch, None)
    at = _uygulama("🏭 Sektör", google=False)
    at.run()
    at.selectbox(key="sektor_secim").set_value("Ulaştırma").run()
    at.session_state["sektor_hisse_secim"] = None
    at.pills(key="sektor_hisse_secim").set_value("THYAO").run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state["sayfa"] == "Hisse" and at.session_state["sorgu_kodu"] == "THYAO"


@pytest.fixture
def temel_sahte(monkeypatch):
    import borsapy as bp
    from tests.test_temel_ozet import _bilanco, _gelir

    class Bilgi(dict):
        pass

    class SahteTicker:
        def __init__(self, kod):
            self.info = Bilgi(trailingPE=6.9, priceToBook=1.15, enterpriseToEbitda=10.07, marketCap=224.4e9,
                              floatShares=17.47)

        def get_balance_sheet(self, quarterly=True, financial_group=None):
            return _bilanco()

        def get_income_stmt(self, quarterly=True, financial_group=None):
            return _gelir()

        def get_cashflow(self, quarterly=True, financial_group=None):
            raise RuntimeError("yok")

    monkeypatch.setattr(bp, "Ticker", SahteTicker)
    import numpy as np
    from src import veri
    gunler = pd.bdate_range(end="2026-12-07", periods=250)
    kapanis = pd.Series(np.linspace(250, 310, 250) + np.sin(np.arange(250)) * 3, index=gunler)
    monkeypatch.setattr(veri, "fiyat_gecmisi", lambda kod, periyot="5y", onbellek=True: pd.DataFrame(
        {"Open": kapanis, "High": kapanis * 1.01, "Low": kapanis * 0.99, "Close": kapanis, "Volume": 1e6}))
    import streamlit as st
    st.cache_data.clear()
    from src import evren
    monkeypatch.setattr(evren, "endeks_uyeleri", lambda endeks="XU100": {"XU030": {"THYAO"}, "XU100": {"THYAO", "BIMAS"},
                                                                         "XYLDZ": {"THYAO", "BIMAS", "PGSUS"}}.get(endeks, set()))


def test_hisse_sayfasi_teknik_temel_ve_endeks_rozeti(sahte_veri, temel_sahte):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message + "\n".join(e.stack_trace) for e in at.exception]
    assert "BIST 30 · BIST 100 · Yıldız Pazar" in _sayfa_metni(at)
    metin = _sayfa_metni(at)
    assert "Osilatörler" in metin and "RSI (14)" in metin and "Genel:" in metin
    metin = _sayfa_metni(at)
    assert "F/K" in metin and "6,90" in metin and "Ödenmiş sermaye" in metin
    assert "Mali tablo karnesi" in "".join(e.label for e in at.expander) and "Kârlılık" in metin and "Hasılattan net kâra" in metin
    metin = _sayfa_metni(at)
    assert "Neden düştü / yükseldi" in metin and "Şirkete özel" in metin
    at.segmented_control(key="hareket_donem").set_value("Aylık").run()
    assert not at.exception and "Aylık:" in _sayfa_metni(at)
    for donem in ("6 Aylık", "1 Yıllık"):
        assert donem in at.segmented_control(key="hareket_donem").options
        at.segmented_control(key="hareket_donem").set_value(donem).run()
        assert not at.exception and f"{donem}:" in _sayfa_metni(at)
    # THYAO havayolu: emtia/makro satırı (Brent) görünür
    assert "Emtia/makro" in _sayfa_metni(at)


def test_neden_bolumu_analiz_hata_verirse_cokmez(sahte_veri, monkeypatch):
    """Canlıda güncelleme sonrası eski modül 'unexpected keyword' TypeError verdi (10.12.2026): bölüm çökmemeli."""
    from src import hareket_analizi as ha
    from streamlit.testing.v1 import AppTest

    gercek = ha.analiz
    cagri = {"n": 0}

    def eski_surum(*a, faktorler=None, emsal_notu=None, **k):
        cagri["n"] += 1
        if faktorler is not None or emsal_notu is not None:
            raise TypeError("analiz() got an unexpected keyword argument 'faktorler'")
        return gercek(*a, **k)

    monkeypatch.setattr(ha, "analiz", eski_surum)
    monkeypatch.setattr("importlib.reload", lambda m: m)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    at.segmented_control(key="hareket_donem").set_value("Aylık").run()
    assert not at.exception, [e.message for e in at.exception]
    assert "Aylık:" in _sayfa_metni(at) and cagri["n"] >= 2

    monkeypatch.setattr(ha, "analiz", lambda *a, **k: (_ for _ in ()).throw(TypeError("bozuk veri")))
    at.segmented_control(key="hareket_donem").set_value("Haftalık").run()
    assert not at.exception, [e.message for e in at.exception]
    assert "açıklanamadı" in _sayfa_metni(at)


def test_haberler_sayfasi_kategoriler(sahte_veri):
    at = _uygulama("📰 Haberler", google=False)
    at.run()
    assert not at.exception and "KAP bildirimleri" in _sayfa_metni(at)
    for tur in ("Gündem", "Dünya", "Döviz", "Altın", "Emtia", "Hisse"):
        at.segmented_control(key="haber_turu").set_value(tur).run()
        assert not at.exception, [e.message for e in at.exception]
        assert f"{tur} haberleri" in _sayfa_metni(at) and "example.com/h" in _sayfa_metni(at)
        assert "Neden düştü / yükseldi" not in _sayfa_metni(at)  # Emtia ve Döviz'e taşındı (14.12.2026)


def test_kap_listesi_adim_adim_ve_devre_kesici_ayri(sahte_veri, monkeypatch):
    import streamlit as st

    from src import kap_akisi

    def kayit(i, kod, kategori):
        return {"kod": kod, "kodlar": [kod], "sirket": "", "tarih": "24.12.2026", "saat": "10:00", "baslik": f"bildirim-{i}-", "ozet": "",
                "url": "", "kategori": kategori}
    liste = [kayit(i, "ASELS", "Diğer") for i in range(70)] + [kayit(i, "THYAO", "Devre kesici") for i in range(70, 73)]
    monkeypatch.setattr(kap_akisi, "son", lambda *a, **k: liste)
    st.cache_data.clear()   # önceki testin KAP listesi bellekte kalmasın
    at = _uygulama("📰 Haberler", google=False)
    at.run()
    m = _sayfa_metni(at)
    assert not at.exception and "70 bildirim, en yeni 60 tanesi aşağıda. Ayrıca 3 devre kesici" in m and "bildirim-65-" not in m
    at.button(key="kap_daha").click().run()
    m = _sayfa_metni(at)
    assert "70 bildirim." in m and "bildirim-65-" in m and "bildirim-71-" not in m
    at.selectbox(key="kap_kategori").set_value("Devre kesici").run()
    assert not at.exception and "bildirim-71-" in _sayfa_metni(at)
    st.cache_data.clear()


def test_kap_kapaliysa_sayfa_nedenini_soyler(sahte_veri, monkeypatch):
    import streamlit as st

    from src import kap_akisi

    def kapali(*a, **k):
        raise RuntimeError("KAP şu an yanıt vermiyor. Eksik liste göstermemek için liste boş bırakıldı")
    monkeypatch.setattr(kap_akisi, "son", kapali)
    st.cache_data.clear()   # önceki testin KAP listesi bellekte kalmasın
    at = _uygulama("📰 Haberler", google=False)
    at.run()
    assert not at.exception and any("yanıt vermiyor" in e.value for e in at.error)


def test_emtia_doviz_neden_bolumu(sahte_veri):
    """'Neden düştü / yükseldi?' Emtia ve Döviz sayfasında: ons altın, ons gümüş ve dolar (Mustafa 14.12.2026)."""
    at = _uygulama("💱 Emtia ve Döviz", google=False)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert _sayfa_metni(at).count(">Neden düştü / yükseldi<") == 1   # altın, gümüş ve dolar tek bölümde
    for varlik in ("Ons altın", "Ons gümüş", "Dolar/TL"):
        at.segmented_control(key="emtia_neden_varlik").set_value(varlik).run()
        for donem in ("Haftalık", "1 Yıllık"):
            at.segmented_control(key="emtia_neden_donem").set_value(donem).run()
            assert not at.exception, [e.message for e in at.exception]
            metin = _sayfa_metni(at)
            assert f"**{varlik}** " in metin or f"{varlik} bu dönemde belirgin hareket etmedi" in metin


def test_endeks_filtresi_tarama_ve_kap(sahte_veri, temel_sahte):
    at = _uygulama("📰 Haberler", google=False)
    at.run()
    at.segmented_control(key="kap_endeks").set_value("BIST 30").run()
    assert not at.exception and "THYAO" in _sayfa_metni(at)
    _sayfa_ac(at, "📋 Tarama")
    at.session_state["tarama_sonucu"] = (pd.DataFrame(), "x")
    at.run()
    assert not at.exception


def test_rapor_secici_kategoriler_ve_okunur_adlar(sahte_veri):
    at = _uygulama("📄 Raporlar", google=False)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert "Günlük" in at.segmented_control(key="rapor_kategori").options
    gunluk = at.pills(key="rapor_turu_Günlük").options
    assert "Altın, gümüş ve dolar" in gunluk and "Haftalık tarama" in gunluk
    assert "Haftalık tarama" in _sayfa_metni(at)  # ilk tür otomatik açık
    at.pills(key="rapor_turu_Günlük").set_value("Altın, gümüş ve dolar").run()
    assert not at.exception and "#### Altın, gümüş ve dolar" in _sayfa_metni(at)
    at.segmented_control(key="rapor_kategori").set_value("Testler").run()
    assert not at.exception and at.pills(key="rapor_turu_Testler").options


def test_rapor_basliginda_ve_tarih_seciminde_calisma_saati(sahte_veri):
    import re as _re
    at = _uygulama("📄 Raporlar", google=False)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    saat = r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}"
    assert _re.search(r"#### Haftalık tarama · [^\n]*" + saat, _sayfa_metni(at)), "başlıkta saat yok"
    secim = [s for s in at.selectbox if s.key == "rapor_tarih_tarama"]
    if secim:
        assert all(_re.search(saat, s) for s in secim[0].options)


def test_hisse_secimi_her_yoldan_yeni_hisseyi_yukler(sahte_veri, kriter_listesi_sahte):
    """Kutudan, Takip listesinden ve adresle gelen seçim her sırayla doğru hisseyi yükler; aynı hisse yeniden seçilebilir."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=120)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.run()
    kod = lambda: at.session_state["sorgu_kodu"] if "sorgu_kodu" in at.session_state else None  # noqa: E731
    secenek = {o.split(" · ")[0]: o for o in at.selectbox(key="hisse_secim").options}
    takipten = lambda: _ac(at, sayfa="Listeler").button(key="satir_dugme_takip_ASELS").click().run()  # noqa: E731

    at.selectbox(key="hisse_secim").set_value(secenek["THYAO"]).run()
    assert kod() == "THYAO"
    takipten()
    assert kod() == "ASELS" and at.session_state["sayfa"] == "Hisse"
    assert at.selectbox(key="hisse_secim").value is None  # kutuda eski ad kalmaz
    # Takipten aynı hisse yeniden seçilebilir
    at.selectbox(key="hisse_secim").set_value(secenek["BIMAS"]).run()
    assert kod() == "BIMAS"
    takipten()
    assert kod() == "ASELS" and at.session_state["sayfa"] == "Hisse"
    # Daha önce seçilmiş hisse kutudan tekrar seçilince de yüklenir
    at.selectbox(key="hisse_secim").set_value(secenek["THYAO"]).run()
    assert kod() == "THYAO"
    # Başka sayfadan bir hisseye gidilip dönülünce kutudan seçim çalışır
    _sayfa_ac(at, "🏠 Özet")
    at.run()
    _sayfa_ac(at, "🔎 Hisse")
    at.session_state["sorgu_kodu"] = "BIMAS"
    at.run()
    at.selectbox(key="hisse_secim").set_value(secenek["THYAO"]).run()
    assert kod() == "THYAO"
    assert not at.exception, [e.message for e in at.exception]
    ust = "\n".join(m.value for m in at.markdown)
    assert 'class="kod">THYAO<' in ust  # hisse üst kartı
    assert "class='puan'" in ust


def test_tarama_takip_listesi_son_taramadan(sahte_veri, tmp_path, monkeypatch):
    """Takip listesi: yalnız son tüm BIST taramasında skoru eşiği geçen hisseler (eski sabit liste yok)."""
    from src import canli_takip
    from streamlit.testing.v1 import AppTest

    (tmp_path / "liste_2026-12-01.csv").write_text("kod,bolum,skor,kapanis\nAAA,BIST 100,4.0,1\n", encoding="utf-8")
    (tmp_path / "liste_2026-12-08.csv").write_text(
        "kod,bolum,skor,kapanis\nCCOLA,BIST 100,4.21,80\nTHYAO,BIST 100,3.88,309\nAKBNK,BIST 100,3.15,55\n",
        encoding="utf-8")
    monkeypatch.setattr(canli_takip, "KLASOR", tmp_path)
    from src import tarama
    # Sabit liste dolu olsa bile arayüzdeki takip listesine karışmamalı
    monkeypatch.setattr(tarama, "takip_listesi", lambda *a, **k: ["ASELS", "CCOLA"])
    monkeypatch.setattr(canli_takip, "listeler", lambda klasor=tmp_path: {
        __import__("datetime").date.fromisoformat(y.stem[6:]): pd.read_csv(y) for y in sorted(tmp_path.glob("liste_*.csv"))})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "📋 Tarama"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    dugme = next(b for b in at.button if "Takip listesini tara" in b.label)
    assert "(2 hisse)" in dugme.label  # AKBNK 3,15 eşiğin altında, eski haftanın AAA'sı yok
    assert not at.toggle  # "Eski sabit listeyi de ekle" anahtarı kaldırıldı
    assert not any("sabit liste" in (t.label or "") for t in at.toggle)
    _ac(at, sayfa="Listeler")
    assert "2 hisse, 08.12.2026 taraması" in _sayfa_metni(at)
    assert [b.key for b in at.button if (b.key or "").startswith("satir_dugme_takip_")] == ["satir_dugme_takip_CCOLA", "satir_dugme_takip_THYAO"]


def test_rakami_dogrulanamayan_hisse_uyariyla_listeden_cikar(sahte_veri, tmp_path, monkeypatch):
    """KAP ile tutmayan ya da boş gelen hisse listede yer almaz, adı uyarıyla yazılır; kendi sayfasında uyarı çıkar."""
    from datetime import date

    from src import canli_takip, evren, kap_denetimi as kd
    import streamlit as st

    monkeypatch.setattr(canli_takip, "listeler", lambda *a, **k: {date(2026, 12, 8): pd.DataFrame(
        {"kod": ["CCOLA", "THYAO"], "bolum": "BIST 100", "skor": [4.21, 3.88], "kapanis": [80, 309]})})
    monkeypatch.setattr(kd, "engelliler", lambda df=None: {"THYAO": "satış 10 / KAP 20"})
    monkeypatch.setattr(evren, "evren_verisi", lambda *a, **k: pd.DataFrame(
        {"fk": [3.1, 9.5], "veri_durumu": [kd.TUTMUYOR, kd.TUTUYOR], "veri_notu": ["satış 10 / KAP 20", ""]}, index=["THYAO", "PGSUS"]))
    st.cache_data.clear()
    at = _hisse_uygulamasi()
    assert not at.exception, [e.message for e in at.exception]
    assert any("adil değerine güvenme: satış kaynakta 10, KAP'ta 20 mn TL" in w.value for w in at.warning)
    _ac(at, sayfa="Listeler")
    assert not at.exception, [e.message for e in at.exception]
    assert [b.key for b in at.button if (b.key or "").startswith("satir_dugme_takip_")] == ["satir_dugme_takip_CCOLA"]
    assert any("listede değil: THYAO" in w.value for w in at.warning)
    st.cache_data.clear()


def test_tarama_kaydi_yoksa_sabit_listeye_donmez(sahte_veri, monkeypatch):
    """Tarama kaydı yokken eski sabit liste kullanılmaz: takip listesi boş, tarama düğmesi kapalı."""
    from src import canli_takip, tarama
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(tarama, "takip_listesi", lambda *a, **k: ["ASELS", "CCOLA"])
    monkeypatch.setattr(canli_takip, "listeler", lambda *a, **k: {})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "📋 Tarama"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    dugme = next(b for b in at.button if "Takip listesini tara" in b.label)
    assert "(0 hisse)" in dugme.label and dugme.disabled
    assert not any("ASELS" in m.value for m in [*at.markdown, *at.caption])


def test_kurum_hedefi_yoksa_rapor_linkleri(sahte_veri, monkeypatch):
    from src import kurum_raporlari
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(kurum_raporlari, "liste", lambda kod: {"sayfa": "https://example.com", "raporlar": [
        {"kurum": "Örnek Yatırım", "tarih": "01.12.2026", "oneri": "AL", "hedef": None,
         "link": "https://example.com/r.pdf"}]})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "hedef fiyatı bulunamadı" not in metin or "Kurum raporları" in metin
    assert "Örnek Yatırım" in metin and "r.pdf" in metin


def test_adil_deger_sekmesi(sahte_veri, monkeypatch):
    from src import adil_deger
    from streamlit.testing.v1 import AppTest

    sahte = {"kod": "THYAO", "potansiyel": 0.25, "adil_fiyat": 125.0, "model_sayisi": 2, "belirsizlik": 0.3,
             "not": "Bilgi amaçlıdır, puanı ve kararı etkilemez.",
             "modeller": [{"model": "Sektör F/K'sı", "potansiyel": 0.4, "hedef_carpan": 8.0, "emsal": "Ulaştırma, 6 hisse", "kullanildi": True},
                          {"model": "Sektör PD/DD'si", "potansiyel": 0.1, "hedef_carpan": 1.2, "emsal": "", "kullanildi": True},
                          {"model": "Kendi F/K ortalaması", "potansiyel": 1.8, "hedef_carpan": 20.0, "emsal": "kendi geçmişi", "kullanildi": False}]}
    monkeypatch.setattr(adil_deger, "canli_adil_deger", lambda *a, **k: sahte)
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("puanı ve kararı etkilemez" in i.value for i in at.caption)
    assert any(m.value == "+25%" for m in at.metric)
    metin = "\n".join(m.value for m in at.markdown)
    assert "Sektör F/K'sı" in metin and "kullanılmadı" in metin and "opacity:.45" in metin


def test_tum_bist_asama_ilerlemesi_ve_onbellek(sahte_veri, monkeypatch):
    """1. aşamada her oran sorgusu bildirilir; uygulamada hazır evren verisi varsa yeniden çekilmez."""
    from src import evren, tarama
    from streamlit.testing.v1 import AppTest

    hazir = pd.DataFrame({"fk": [5.0]}, index=pd.Index(["THYAO"], name="kod"))
    monkeypatch.setattr(evren, "evren_verisi", lambda *a, **k: hazir)
    monkeypatch.setattr(evren, "_ekran", lambda olcut=None: pd.DataFrame())
    gorulen = {}

    def sahte_evren_taramasi(*a, **k):
        for o in list(evren.OLCUTLER)[:3]:
            evren._ekran(o)
        gorulen["evren"] = evren.evren_verisi()
        df = asil_puanla(["THYAO"])
        df["bolum"] = "BIST 100"
        return df, gorulen["evren"]

    asil_puanla = tarama.puanla
    monkeypatch.setattr(tarama, "evren_taramasi", sahte_evren_taramasi)
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "📋 Tarama"
    at.run()
    next(b for b in at.button if "Tüm BIST" in b.label).click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert gorulen["evren"] is not None and list(gorulen["evren"].index) == ["THYAO"]
    assert getattr(evren._ekran, "_izleniyor", False)


def test_ozet_kutusuna_dokununca_grafik(sahte_veri, monkeypatch):
    import borsapy as bp
    from streamlit.testing.v1 import AppTest

    gun = pd.bdate_range(end="2026-12-08", periods=260)

    class SahteSeri:
        def __init__(self, kod):
            self.kod = kod

        def history(self, period="1y"):
            assert period == "1y"
            taban = {"XU100": 10000.0, "USD": 40.0}.get(self.kod, 100.0)
            return pd.DataFrame({"Close": [taban * (1 + i / 1000) for i in range(len(gun))]}, index=gun)

    monkeypatch.setattr(bp, "Index", SahteSeri)
    monkeypatch.setattr(bp, "FX", SahteSeri)
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    _ac(at, sayfa="Piyasa")
    assert at.selectbox(key="piyasa_grafik_secim").value == "BIST 100"   # ilk kalem açık gelir
    metin = "\n".join(m.value for m in at.markdown)
    assert "**BIST 100**, 1 ay" in metin
    assert at.get("arrow_vega_lite_chart") or at.get("vega_lite_chart")
    for donem in ("1 hafta", "3 ay", "6 ay", "1 yıl"):
        at.segmented_control(key="piyasa_grafik_donem").set_value(donem).run()
        assert not at.exception, [e.message for e in at.exception]
        assert f"**BIST 100**, {donem}" in "\n".join(m.value for m in at.markdown)
    # 1 yılda yaklaşık %29 artış (260 iş günü, günde binde 1)
    assert "+%2" in "\n".join(m.value for m in at.markdown)


def test_emtia_kendi_sayfasinda_piyasada_yinelenmez(sahte_veri, monkeypatch):
    """Altın, gümüş, petrol ve döviz yalnız Emtia'da; endeksler ve dünya Piyasa'da (Mustafa 22.12.2026 "Emtialarda gene
    bir ekranda olsa iyiydi")."""
    from streamlit.testing.v1 import AppTest
    from src import kuresel, piyasa

    emtia = ("Gram altın", "Brent petrol ($)", "Dolar/TL")
    monkeypatch.setattr(piyasa, "ozet", lambda *a, **k: [{"ad": ad, "grup": "Emtia", "deger": 100.0, "degisim_gun": 0.01}
                                                         for ad in ("BIST 100", "Dolar/TL", "Gram altın", "Brent petrol ($)")])
    monkeypatch.setattr(kuresel, "topla", lambda: [
        {"ad": ad, "grup": g, "tur": "fiyat", "deger": 5.0, "degisim": 0.01, "degisim_bp": None, "zaman": None}
        for ad, g in (("DAX", "Küresel"), ("Brent petrol ($)", "Petrol"), ("Dolar/TL", "Türkiye"),
                      ("Platin ($)", "Değerli metaller"))])
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()

    def say(metin, adlar):   # fiyat hücresi kalın yazılır; "Neden" tablosundaki etken adı fiyat değildir
        return [metin.count(f"<td>{ad.replace('$', '&#36;')}</td><td><b>") for ad in adlar]

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    _ac(at, sayfa="Piyasa")
    assert list(at.selectbox(key="piyasa_grafik_secim").options) == ["BIST 100"]
    metin = _sayfa_metni(at)
    assert say(metin, ("BIST 100", "DAX", *emtia, "Platin ($)")) == [1, 1, 0, 0, 0, 0]
    _ac(at, sayfa="Emtia")
    assert list(at.selectbox(key="emtia_grafik_secim").options) == ["Gram altın", "Brent petrol ($)", "Dolar/TL"]
    metin = _sayfa_metni(at)
    assert say(metin, ("BIST 100", "DAX", *emtia, "Platin ($)")) == [0, 0, 1, 1, 1, 1]
    assert metin.index("Gram altın") < metin.index("Brent petrol") and not at.tabs
    at.button(key="emtia_tazele").click().run()
    assert not at.exception, [e.message for e in at.exception]
    st.cache_resource.clear()


@pytest.mark.parametrize("rsi, beklenen", [(74.0, "Aşırı ısınmış"), (28.0, "Aşırı satım bölgesinde"),
                                           (33.0, "Aşırı satıma yakın"), (50.0, "Nötr")])
def test_rsi_etiketi_alim_bolgesi_altinda(sahte_veri, monkeypatch, rsi, beklenen):
    from src import seviyeler
    from streamlit.testing.v1 import AppTest

    asil = seviyeler.analiz
    monkeypatch.setattr(seviyeler, "analiz", lambda kod: {**asil(kod), "rsi_haftalik": rsi})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert beklenen.lower().split(" (")[0] in metin and metin.index("Alım bölgesi mi?") < metin.index("Haftalık RSI</td>")


def test_hazir_veri_varsa_rapor_hemen_acilir_ve_tarihi_gorunur(sahte_veri, monkeypatch, tmp_path):
    """Hazır paketteki rapor canlı hesap yapılmadan gösterilir; 'Canlı güncelle' baştan hesaplar."""
    from datetime import datetime
    from src import hazir_veri as hv, sirket_raporu as sr
    from streamlit.testing.v1 import AppTest

    r = sr.olustur("THYAO", oranlar=pd.DataFrame(), sektor_listesi=[], skor_hesapla=False)
    r.ad = "HAZIR PAKETTEN"
    zaman = datetime.now(hv.TR)
    yol = tmp_path / "hazir.pkl.gz"
    yol.write_bytes(hv.paket_yaz({"rapor_THYAO": (r, zaman)}))
    monkeypatch.setattr(hv, "yerel_yol", lambda: yol)
    asil_olustur, cagri = sr.olustur, []
    monkeypatch.setattr(sr, "olustur", lambda *a, **k: (cagri.append(a), asil_olustur(*a, **k))[1])
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert "HAZIR PAKETTEN" in "\n".join(m.value for m in at.markdown)
    assert any(f"Hazır veri {zaman:%d.%m.%Y}" in c.value for c in at.caption)
    assert not cagri  # canlı hesap yapılmadı
    next(b for b in at.button if "Canlı güncelle" in b.label).click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert cagri and "HAZIR PAKETTEN" not in "\n".join(m.value for m in at.markdown)
    st.cache_resource.clear()


def test_hazir_paket_tazelik_ve_bozuk_paket():
    from datetime import datetime, timedelta
    from src import hazir_veri as hv

    sali = datetime(2026, 12, 8, 12, 0, tzinfo=hv.TR)
    assert hv.taze_mi(sali - timedelta(hours=5), sali)
    assert not hv.taze_mi(sali - timedelta(hours=40), sali)
    pazartesi_sabah = datetime(2026, 12, 7, 8, 0, tzinfo=hv.TR)
    assert hv.taze_mi(datetime(2026, 12, 4, 18, 45, tzinfo=hv.TR), pazartesi_sabah)  # cuma akşamı
    assert hv.paket_oku(b"bozuk") == {} and hv.paket_oku(None) == {}
    ham = hv.paket_yaz({"x": (1, sali)})
    assert hv.kayit_al(hv.paket_oku(ham), "x", sali + timedelta(hours=1)) == (1, sali)


def test_hisse_aramasi_yalnizca_raporu_acar_favoriye_eklemez(sahte_veri):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    _ac(at, sayfa="Hisse")
    once = ["THYAO"]
    at.session_state["favoriler"] = list(once)
    kutu = at.selectbox(key="hisse_secim")
    secenek = next(o for o in kutu.options if o.startswith("BIMAS"))
    kutu.set_value(secenek).run()
    assert not at.exception, [e.message for e in at.exception]
    assert list(at.session_state["favoriler"]) == once
    assert at.session_state["sorgu_kodu"] == "BIMAS" and at.session_state["sayfa"] == "Hisse"
    assert 'class="kod">BIMAS<' in "\n".join(m.value for m in at.markdown)  # hisse üst kartı


def test_favori_rapordan_eklenir_ve_cikarilir(sahte_veri, monkeypatch):
    """Favoriler Bugün > Takip ettiklerimde yeni'de; ekleme ve çıkarma hisse sayfasındaki düğmeyle."""
    from src import birlesik_strateji
    from streamlit.testing.v1 import AppTest

    # Gizli depoyu kopyalayan işlerde gerçek sepet okunur; sepetteki favori bu listede satır almaz (22.12.2026)
    monkeypatch.setattr(birlesik_strateji, "hedef", lambda *a, **k: None)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["favoriler"] = ["THYAO", "AAAA1"]
    _ac(at)
    assert "Devre Kesici" in _sayfa_metni(at) and "Pay Geri Alım" not in _sayfa_metni(at)   # yalnız son 3 gün
    at.button(key="satir_dugme_fav_THYAO").click().run()
    assert at.session_state["sorgu_kodu"] == "THYAO" and at.session_state["sayfa"] == "Hisse"
    at.button(key="fav_rapor_THYAO").click().run()
    assert at.session_state["favoriler"] == ["AAAA1"]
    _ac(at, sorgu_kodu="BIMAS")
    at.button(key="fav_rapor_BIMAS").click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert "BIMAS" in at.session_state["favoriler"]
    assert "Favoriden çıkar" in at.button(key="fav_rapor_BIMAS").label


def test_neden_dustu_olaylar_onem_sirasinda_devre_kesici_neden_sayilmaz(sahte_veri, monkeypatch):
    from src import veri
    from streamlit.testing.v1 import AppTest

    gun = pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=260)
    kapanis = [100.0] * 239 + [100.0 * 1.02 ** i for i in range(1, 22)]
    monkeypatch.setattr(veri, "fiyat_gecmisi", lambda kod, periyot="1y": pd.DataFrame(
        {"Open": kapanis, "High": kapanis, "Low": kapanis, "Close": kapanis, "Volume": 1e6}, index=gun))
    monkeypatch.setattr(veri, "endeks_gecmisi", lambda kod="XU100", periyot="1y": pd.DataFrame(
        {"Close": [100.0] * 260, "Volume": 1e6}, index=gun))
    import streamlit as st
    st.cache_data.clear()

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    at.segmented_control(key="hareket_donem").set_value("Aylık").run()
    assert not at.exception, [e.message for e in at.exception]
    metin = "\n".join(m.value for m in at.markdown)
    assert any(e.label.startswith("Dönemin olayları") for e in at.expander)
    onemli = metin[metin.index("Aylık:"):]
    assert onemli.index("Pay Geri Alım") < onemli.index("Özel Durum")
    assert "KAP · Pay geri alımı" in onemli.replace("KAP</span>, ", "")


def test_adil_deger_cikmazsa_neden_sade_dille(sahte_veri, monkeypatch):
    from src import adil_deger
    from streamlit.testing.v1 import AppTest

    sahte = {"kod": "THYAO", "potansiyel": None, "adil_fiyat": None, "model_sayisi": 0, "belirsizlik": None,
             "not": "Bilgi amaçlıdır, puanı ve kararı etkilemez.", "neden": "En az 2 model sonucu gerekli; yeterli veri yok.",
             "modeller": [{"model": "Sektör F/K'sı", "potansiyel": 2.43, "hedef_carpan": 10.1, "emsal": "", "kullanildi": False},
                          {"model": "Sektör PD/DD'si", "potansiyel": -0.68, "hedef_carpan": 0.8, "emsal": "", "kullanildi": False}]}
    monkeypatch.setattr(adil_deger, "canli_adil_deger", lambda *a, **k: sahte)
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "2 modelden 2 tanesi aşırı uçta kaldı" in metin and "çok sert" in metin and "biri ucuz biri pahalı" in metin


def test_adil_deger_uygun_emsal_yoksa_model_dusulur_fark_buyukse_belirsiz(sahte_veri, monkeypatch):
    from src import adil_deger
    from streamlit.testing.v1 import AppTest

    sahte = {"kod": "THYAO", "potansiyel": -0.35, "adil_fiyat": 65.0, "model_sayisi": 3, "belirsizlik": 0.69,
             "not": "Bilgi amaçlıdır, puanı ve kararı etkilemez.",
             "modeller": [{"model": "Sektör F/K'sı", "potansiyel": -0.35, "hedef_carpan": 7.4, "emsal": "tüm likit hisseler, 160 hisse", "kullanildi": True},
                          {"model": "Sektör PD/DD'si", "potansiyel": -0.6, "hedef_carpan": 0.4, "emsal": "Ulaştırma, 6 hisse", "kullanildi": True},
                          {"model": "Kendi F/K ortalaması", "potansiyel": 0.09, "hedef_carpan": 12.3, "emsal": "kendi geçmişi", "kullanildi": True}]}
    monkeypatch.setattr(adil_deger, "canli_adil_deger", lambda *a, **k: sahte)
    from src import adil_aralik
    sys.path.insert(0, str(KOK / "tests"))
    from test_adil_aralik import ALT, _evren
    ev = _evren()
    ev.loc["TAVHL", "fd_favok_tarihsel_ort"] = 6.0   # modeller yakın: aralık verilir (uzaksa "belirsiz")
    aralik = adil_aralik.hesapla("TAVHL", ev, 285.0, net_borc_tl=20e9, alt=ALT)
    monkeypatch.setattr(adil_aralik, "hesapla", lambda *a, **k: aralik)
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert "class='bant'" in _sayfa_metni(at)   # üstteki çubuk aynı hesaptan
    metin = _sayfa_metni(at)
    assert any(m.label == "Adil aralık" and " – " in m.value for m in at.metric)
    assert any(m.label == "Belirsizlik" and m.value == "Yüksek" for m in at.metric)
    assert "geçmişte ortalama 12,3 F/K" in metin and "Aralığa katılmayan" not in metin
    assert any("Simply Wall St" in c.value for c in at.caption)
    assert "uygun benzer şirket yok, kullanılmadı" in metin
    assert "**Belirsiz.**" in metin and "Sektöre göre adil aralık" in metin
    assert not any(m.value == "-35%" for m in at.metric)


def test_araliga_katilmayan_uc_sonuc_ilk_ekranda(sahte_veri, monkeypatch):
    """THYAO, 27.12.2026: kendi ortalamamızla borcu sayan sonuç 98 TL, aşırı uçta; aralık 312-365 tek yöntemden. 98 gizli kalmaz."""
    import streamlit as st
    from src import adil_aralik as aa
    sys.path.insert(0, str(KOK / "tests"))
    from test_adil_aralik import _sonuc

    s = {"uyeler": ["THYAO"], "yontem": "", "gerekceler": [], "grup": "Havayolu",
         **_sonuc(337.25, ("F/K", (312, 339, 365)), ("FD/FAVÖK", (60, 98, 130)))}
    monkeypatch.setattr(aa, "hesapla", lambda *a, **k: s)
    st.cache_data.clear()
    metin = _sayfa_metni(_hisse_uygulamasi())
    ust = metin[metin.index("class='puan'"):metin.index("Neden alınır")]
    assert "class='bant'" in ust and "belirsizlik yüksek" in ust
    assert "Aralığa katılmayan sonuç:</span> Faaliyet kârı ve borca göre <b>98,0 TL</b> (fiyattan −%71)" in ust and "yalnız bir yönteme dayanıyor" in ust


def test_adil_aralik_yoksa_yontemlerin_fiyati_ilk_ekranda(sahte_veri, monkeypatch):
    """Aralık gizlenince boşluk kalmaz: her yöntemin fiyatı ve kısa neden puanın hemen altında, bir kez yazılır."""
    import re
    import streamlit as st
    from src import adil_aralik as aa
    sys.path.insert(0, str(KOK / "tests"))
    from test_adil_aralik import _sonuc, thyao_canli

    def ac(s):
        s = {"uyeler": ["THYAO"], "yontem": "", "gerekceler": [], "grup": "Havayolu", **s}
        monkeypatch.setattr(aa, "hesapla", lambda *a, **k: s)
        st.cache_data.clear()
        metin = _sayfa_metni(_hisse_uygulamasi())
        assert "class='bant'" not in metin and metin.count("Tek bir adil değer verilemiyor") == 1
        ust = metin[metin.index("class='puan'"):metin.index("Neden alınır")]
        return metin, re.sub(r"<br>", " ", ust)

    metin, ust = ac(thyao_canli())
    assert "yöntemlere göre" in ust and "<b>220</b>" in ust and "<b>441</b>" in ust and "+%31" in ust and "−%35" in ust
    assert metin.count("Net kâra göre ucuz, faaliyet kârı") == 1 and "Yöntemler birbirinden çok uzak" not in metin
    _, ust = ac(_sonuc(100, ("PD/DD–ROE", (60, 95, 130)), ("F/K (tekrarlayan kâr)", (65, 98, 135))))
    assert "<th>Aralık</th>" in ust and "60,0–130" in ust and aa.GENIS_NEDEN in ust
    _, ust = ac(_sonuc(100, ("F/K", (240, 250, 260)), ("FD/FAVÖK", (210, 220, 230))))
    assert "güvenilir sonuç yok" in ust and "<b>220" not in ust and "<span class='sonuk'>220</span>" in ust
    _, ust = ac(_sonuc(100, ("PD/DD–ROE", (290, 300, 310)), ("F/K", (55, 60, 65)), ("FD/FAVÖK", (110, 120, 130))))
    assert ust.count("aşırı uçta, sayılmadı") == 1 and "<b>120</b>" in ust and "<b>300" not in ust
    # Rakamı KAP ile doğrulanamayan hissede yöntem fiyatı yazılmaz
    import streamlit_app as app
    s = thyao_canli()
    cizilen = []
    monkeypatch.setattr(app, "adil_aralik_hesabi", lambda *a: (s, 337.25))
    monkeypatch.setattr(app, "yontem_tablosu", cizilen.append)
    import types
    r = types.SimpleNamespace(karar=("sinirda",), skor={"skor": 3.0})
    for uyari, sayi in (("rakamlar doğrulanamadı", 0), (None, 1)):
        monkeypatch.setattr(app, "veri_uyarisi", lambda k, u=uyari: u)
        app.hisse_sonucu("THYAO", r, 337.25)
        assert len(cizilen) == sayi


def test_geri_tusu_icin_sayfa_ve_hisse_adrese_yazilir(sahte_veri):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert not dict(at.query_params)  # ana sayfada adres boş: geri tuşu uygulamadan çıkar
    at.segmented_control(key="sayfa").set_value("Diğer").run()
    assert at.query_params["s"] in ("diger", ["diger"]) and at.query_params["b"] in ("raporlar", ["raporlar"])
    # Geri tuşu: tarayıcı önceki adrese (boş) döner, uygulama yeniden çalışır
    at.query_params.clear()
    at.run()
    assert not at.exception and at.session_state["sayfa"] == "Bugün"


def test_adresteki_hisse_raporu_acilir(sahte_veri):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.query_params["s"] = "hisse"
    at.query_params["h"] = "thyao"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state["sayfa"] == "Hisse" and at.session_state["sorgu_kodu"] == "THYAO"
    assert "THYAO" in _sayfa_metni(at)


def test_hisse_raporunda_bilgi_etiketleri(sahte_veri, monkeypatch):
    from src import etiketler
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(etiketler, "hisse_etiketleri", lambda kod, sira, **k: [
        {"etiket": "Dinlenmiş büyük", "aciklama": "4-2 yıl önce endekse göre %+120, son 2 yılda %-10.",
         "ne_demek": etiketler.ETIKETLER["Dinlenmiş büyük"]}])
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "Dinlenmiş büyük" in metin and "son 2 yılda %-10" in metin and "skoru ve kararı etkilemez" in metin


def test_ozette_piyasa_kapisi_ve_dagilim(sahte_veri, monkeypatch):
    from src import birlesik_strateji, teknik
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(teknik, "piyasa_durumu", lambda *a, **k: {"rejim": "dusus", "fark": -0.19, "metin": ""})
    monkeypatch.setattr(birlesik_strateji, "hedef", lambda *a, **k: {
        "tarih": "2026-12-08", "reel_faiz": 0.059, "dagilim": {"hisse": 0.4, "altin": 0.2, "fon": 0.4}})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    # Bugün: öneri, altında kâğıttaki paylar; bantlar ve piyasa işareti Piyasa sayfasında
    assert all(x in metin for x in ("</i>Hisse <b>%40</b>", "</i>Altın <b>%20</b>", "</i>Fon <b>%40</b>"))
    assert "Para KTV'de kalsın, sepeti alma" in metin and "alım önerisi değil" in metin   # 23.12.2026 denetimi
    assert metin.index("sepeti alma") < metin.index("Kâğıt üzerindeki strateji") < metin.index("</i>Hisse <b>%40</b>")
    assert metin.lower().count("yatırım tavsiyesi") == 1 and "Piyasa işareti" not in metin
    _ac(at, sayfa="Piyasa")
    metin = _sayfa_metni(at)
    assert "Piyasa işareti: Zayıf" in metin and "%19 altında" in metin
    assert "Kapı kapalıyken yeni hisse alımı" not in metin and "yalnız bilgi" in metin
    assert "reel faiz %5,9" in metin and "%5 ve üstündeyse hisseye %40" in metin
    assert "08.12.2026" in metin
    # Kapı kapalı ve dağılım kapıdan bağımsız: ekran iki kuralın ilişkisini açıkça söyler
    assert "kapıdan bağımsız" in metin


def test_ozette_kapi_dagilima_bagliysa_hisse_yuzde_sifir(sahte_veri, monkeypatch):
    from src import birlesik_strateji, teknik
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(teknik, "piyasa_durumu", lambda *a, **k: {"rejim": "dusus", "fark": -0.19, "metin": ""})
    monkeypatch.setattr(birlesik_strateji, "kapi_dagilima_bagli", lambda: True)
    monkeypatch.setattr(birlesik_strateji, "hedef", lambda *a, **k: {
        "tarih": "2026-12-08", "reel_faiz": 0.059, "dagilim": {"hisse": 0.4, "altin": 0.2, "fon": 0.4}})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert all(x in metin for x in ("</i>Hisse <b>%0</b>", "</i>Altın <b>%20</b>", "</i>Fon <b>%80</b>"))


def test_hisse_sayfasi_kapi_yalniz_bilgi(sahte_veri, monkeypatch):
    from src import seviyeler, teknik
    from streamlit.testing.v1 import AppTest

    asil = seviyeler.analiz
    monkeypatch.setattr(seviyeler, "analiz", lambda kod: {**asil(kod), "bolge": "Alım bölgesi"})
    monkeypatch.setattr(teknik, "piyasa_durumu", lambda *a, **k: {"rejim": "dusus", "fark": -0.19, "metin": ""})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    # Kapı yalnız bilgi: "Yeni alım yok" kartı yok, not var
    assert "Yeni alım yok" not in metin and "piyasa kapısı kapalı" not in metin
    assert "yalnız bilgidir" in metin
    # Tek 40 haftalık ortalama: sayfada 301.88 (hazır değer) dışında başka 40h değeri yok
    assert "40 haftalık ort. 301,88" in metin and "40 hafta 301.88" in metin and "<b>301,88</b>" in metin


def test_ortak_ticker_ayni_nesneyi_suresince_dondurur():
    import streamlit_app as app

    olusan = []

    class Sahte:
        def __init__(self, s):
            olusan.append(s)

    saat = [0.0]
    T = app._ortak_ticker_fabrikasi(Sahte, omur=300, azami=2, saat=lambda: saat[0])
    a = T("KTLEV")
    assert T("ktlev") is a and len(olusan) == 1
    saat[0] = 301
    assert T("KTLEV") is not a  # süre dolunca yenisi
    T("THYAO"); T("ASELS")  # azami 2: en eskisi düşer
    assert len(olusan) == 4
    T("KTLEV")
    assert len(olusan) == 5


def test_fiyat_onbellegi_seansta_bayatlar():
    from datetime import datetime

    import streamlit_app as app

    sabah = datetime(2026, 12, 9, 8, 0)
    assert not app.fiyat_onbellegi_bayat_mi(sabah, datetime(2026, 12, 9, 9, 30))   # seans öncesi
    assert app.fiyat_onbellegi_bayat_mi(sabah, datetime(2026, 12, 9, 14, 43))      # gün içinde eski fiyat
    assert not app.fiyat_onbellegi_bayat_mi(datetime(2026, 12, 9, 14, 40), datetime(2026, 12, 9, 14, 43))
    assert not app.fiyat_onbellegi_bayat_mi(datetime(2026, 12, 9, 18, 30), datetime(2026, 12, 9, 22, 0))  # kapanıştan sonra
    assert app.fiyat_onbellegi_bayat_mi(datetime(2026, 12, 9, 17, 0), datetime(2026, 12, 9, 22, 0))
    assert not app.fiyat_onbellegi_bayat_mi(sabah, datetime(2026, 12, 12, 14, 0))  # cumartesi


def test_taze_fiyat_sarmalayicisi_bayat_dosyayi_siler(tmp_path, monkeypatch):
    import os

    import streamlit_app as app

    dosya = tmp_path / "X.parquet"
    dosya.write_text("eski")
    os.utime(dosya, (0, 0))
    cagri = []
    monkeypatch.setattr(app, "fiyat_onbellegi_bayat_mi", lambda y, s: True)
    f = app._taze_fiyat_sarmalayicisi(lambda k, p, o: cagri.append((k, p, o, dosya.exists())), lambda k, p: dosya)
    f("KTLEV", "2y")
    assert cagri == [("KTLEV", "2y", True, False)]


def test_tek_ucus_eszamanli_cagrilar_tek_istek_paylasir():
    import threading
    import time

    import pandas as pd

    import streamlit_app as app

    sayac = []

    def yavas(kod, donemler):
        sayac.append(kod)
        time.sleep(0.3)
        return pd.DataFrame({"a": [1]})

    f = app._tek_ucus(yavas, omur=60)
    sonuclar = []
    isler = [threading.Thread(target=lambda: sonuclar.append(f("KTLEV", [2026, 2025]))) for _ in range(4)]
    for t in isler:
        t.start()
    for t in isler:
        t.join()
    assert sayac == ["KTLEV"] and len(sonuclar) == 4
    sonuclar[0].loc[0, "a"] = 99  # kopya döner: biri değiştirince ötekiler etkilenmez
    assert f("KTLEV", [2026, 2025]).loc[0, "a"] == 1 and sayac == ["KTLEV"]
    f("THYAO", [2026])
    assert sayac == ["KTLEV", "THYAO"]


def test_tek_ucus_hatayi_saklamaz():
    import streamlit_app as app

    deneme = []

    def bozuk():
        deneme.append(1)
        if len(deneme) == 1:
            raise RuntimeError("geçici")
        return 5

    f = app._tek_ucus(bozuk)
    try:
        f()
    except RuntimeError:
        pass
    assert f() == 5 and len(deneme) == 2


def test_tek_ucus_sure_dolunca_yeniden_alir():
    import streamlit_app as app

    saat = [0.0]
    say = []
    f = app._tek_ucus(lambda: say.append(1) or len(say), omur=10, saat=lambda: saat[0])
    assert f() == 1 and f() == 1
    saat[0] = 11
    assert f() == 2

def test_capraz_kontrol_rozeti_hisse_sayfasinda(sahte_veri, monkeypatch, tmp_path):
    """Paketteki çapraz kontrol 'eski' derse hisse sayfasında uyarı çıkar; ekranda ağ çağrısı yok."""
    from datetime import date, datetime
    from src import capraz_kontrol as ck, hazir_veri as hv, sirket_raporu as sr
    from streamlit.testing.v1 import AppTest

    r = sr.olustur("THYAO", oranlar=pd.DataFrame(), sektor_listesi=[], skor_hesapla=False)
    kayit = ck.degerlendir({"kod": "THYAO", "fiyat_uyg": 300.0, "tarih_uyg": date(2026, 12, 8),
                            "fiyat_tv": 310.5, "tarih_tv": date(2026, 12, 9),
                            "fiyat_yahoo": 310.5, "tarih_yahoo": date(2026, 12, 9)}, date(2026, 12, 9))
    zaman = datetime.now(hv.TR)
    yol = tmp_path / "hazir.pkl.gz"
    yol.write_bytes(hv.paket_yaz({"rapor_THYAO": (r, zaman), "dogrulama": ({"THYAO": kayit}, zaman)}))
    monkeypatch.setattr(hv, "yerel_yol", lambda: yol)
    monkeypatch.setattr(ck, "uret", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ekranda ağ çağrısı")))
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    uyarilar = "\n".join(w.value for w in at.warning)
    assert "Fiyat eski olabilir" in uyarilar and "08.12.2026" in uyarilar
    st.cache_resource.clear()


def test_testlerde_gizli_repo_indirilmez(monkeypatch):
    import streamlit_app as app

    cagri = []
    monkeypatch.setattr(app, "_sir", lambda ad: "sahte-anahtar")
    monkeypatch.setattr(app, "_kisisel_cikti_indir", lambda *a: cagri.append(a) or 1)
    app.kisisel_ciktilari_al()
    assert cagri == []


_SENARYO_ESKI = {
    "tarih": "2026-12-11",
    "guclu_sektorler": [{"sektor": "Banka", "guc_26h": -0.257}, {"sektor": "Ulaştırma", "guc_26h": -0.313},
                        {"sektor": "Spor", "guc_26h": -0.327}],
    "acik_senaryolar": [{"senaryo": "faiz_indirimi", "aciklama": "TCMB politika faizi 13 hafta öncesinden düşük",
                         "olumlu": ["Banka", "GYO"], "olumsuz": [],
                         "gecmiste": {"olumlu 13 hafta": {"olay": 10, "fazla": -0.019, "hukum": "tutmadı"}}}],
}
_SENARYO_YENI = {
    **_SENARYO_ESKI, "olcut": "13 haftalık getiri", "guncellendi": "2026-12-12T07:30",
    "guclu_sektorler": [{"sektor": "Metal ana", "guc_13h": 0.08, "guc_26h": -0.1},
                        {"sektor": "Tekstil", "guc_13h": 0.05, "guc_26h": -0.2}],
    "tum_sektorler": [{"sektor": "Metal ana", "guc_13h": 0.08}, {"sektor": "Tekstil", "guc_13h": 0.05},
                      {"sektor": "Banka", "guc_13h": -0.12}],
    "senaryo_gecmisi": {"faiz_indirimi": {}},
    "ileri_test": {"baslangic": "2026-12-12", "hafta": 0,
                   "13 hafta": {"tum": {"gozlem": 0, "ort_fazla": None, "onde": None, "ort_yuzdelik": None}}},
}


@pytest.mark.parametrize("veri, beklenen", [(_SENARYO_ESKI, ["Son 26 haftada", "Banka", "%-25,7"]),
                                            (_SENARYO_YENI, ["Son 13 haftada", "Metal ana", "%+8,0", "İleri test"])])
def test_sektor_senaryo_bolumu_eski_ve_yeni_bicim(sahte_veri, tmp_path, monkeypatch, veri, beklenen):
    """Sektör sayfasının üstünde 'hangi sektörler öne çıkabilir': en güçlü sektörler, açık senaryo, geçmiş, uyarı."""
    import json as _json
    from streamlit.testing.v1 import AppTest

    dosya = tmp_path / "sektor_senaryo.json"
    dosya.write_text(_json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("SEKTOR_SENARYO_DOSYASI", str(dosya))
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🏭 Sektör"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = "\n".join(m.value for m in at.markdown)
    assert "hangi sektörler öne çıkabilir" in metin and "Açık senaryo" in metin and "tutmadı" in metin
    assert "şanstan tam ayırt edilemiyor" in metin and "yatırım tavsiyesi değildir" in metin
    for b in beklenen:
        assert b in metin, b


@pytest.mark.parametrize("veri, var, yok", [
    ({**_SENARYO_YENI, "guclu_sektorler": [{"sektor": "Banka", "guc_13h": -0.251}, {"sektor": "Sigorta", "guc_13h": -0.337},
                                           {"sektor": "Ulaştırma", "guc_13h": -0.348}], "bist100_13h": -0.255},
     ["Son 13 haftada en az düşen 3 sektör", "Aynı 13 haftada BIST 100: %-25,5", "bütün sektörler düştü"], ["en güçlü 3"]),
    ({**_SENARYO_YENI, "bist100_13h": 0.04},
     ["Son 13 haftada en güçlü 2 sektör", "Aynı 13 haftada BIST 100: %+4,0"], ["en az düşen", "bütün sektörler düştü"]),
    ({**_SENARYO_YENI, "guclu_sektorler": [{"sektor": "Banka", "guc_13h": -0.25}]},
     ["en az düşen 1 sektör", "bütün sektörler düştü"], ["Aynı 13 haftada BIST 100"]),
])
def test_sektor_senaryo_dususte_en_az_dusen_ve_bist100(sahte_veri, tmp_path, monkeypatch, veri, var, yok):
    """Hepsi eksiyken başlık 'en az düşen'; BIST 100'ün aynı dönem değişimi varsa yazılır (yalnız yazı)."""
    import json as _json
    from streamlit.testing.v1 import AppTest

    dosya = tmp_path / "sektor_senaryo.json"
    dosya.write_text(_json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("SEKTOR_SENARYO_DOSYASI", str(dosya))
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🏭 Sektör"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = "\n".join(m.value for m in at.markdown)
    for b in var:
        assert b in metin, b
    for b in yok:
        assert b not in metin, b


def test_bist100_senaryo_degisimi_gunluk_kapanistan(monkeypatch):
    """Dosyada BIST 100 değişimi yoksa günlük kapanıştan aynı dönem hesaplanır."""
    import streamlit_app as app
    gunler = pd.bdate_range("2026-06-01", "2026-12-16")
    kapanis = pd.Series(100.0, index=gunler)
    kapanis[gunler <= "2026-09-11"] = 200.0
    kapanis[gunler > "2026-12-11"] = 999.0
    monkeypatch.setattr(app, "endeks_1y", lambda kod="XU100": pd.DataFrame({"Close": kapanis}))
    assert abs(app._bist100_senaryo_degisimi({"tarih": "2026-12-11"}, "13") + 0.5) < 1e-12
    assert app._bist100_senaryo_degisimi({"tarih": "2026-12-11", "bist100_13h": -0.2}, "13") == -0.2
    monkeypatch.setattr(app, "endeks_1y", lambda kod="XU100": None)
    assert app._bist100_senaryo_degisimi({"tarih": "2026-12-11"}, "13") is None


def test_sektor_senaryo_dosyasi_yoksa_bolum_gizli(sahte_veri, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SEKTOR_SENARYO_DOSYASI", str(tmp_path / "yok.json"))
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🏭 Sektör"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert "hangi sektörler öne çıkabilir" not in "\n".join(m.value for m in at.markdown)


def test_ayni_hissenin_canli_raporu_tek_kez_hesaplanir(monkeypatch):
    """Sayfa yeniden çalışınca (Ara'ya ikinci basış) yeni iş açılmaz; çubuk %0'da takılı kalmaz."""
    import threading

    import streamlit_app as app

    serbest = threading.Event()
    cagri = []

    def yavas_rapor(kod, _ilerleme=None):
        cagri.append(kod)
        _ilerleme(0.5, "Bilanço")
        serbest.wait(5)
        return kod

    monkeypatch.setattr(app, "rapor", yavas_rapor)
    app._UCUSTAKI.clear()
    is1, durum1 = app.canli_rapor_baslat("ZZZZ")
    is2, durum2 = app.canli_rapor_baslat("ZZZZ")
    assert is1 is is2 and durum1 is durum2  # ikinci çağrı sürmekte olan işe bağlanır, ilerlemeyi görür
    serbest.set()
    assert is1.result(timeout=5) == "ZZZZ" and cagri == ["ZZZZ"]
    is3, _ = app.canli_rapor_baslat("ZZZZ")  # bittikten sonra yeni istek yeni iş açar (önbellekten hızlı döner)
    is3.result(timeout=5)
    assert is3 is not is1
    app._UCUSTAKI.clear()


@pytest.mark.parametrize("google", [True, False])
def test_portfoy_uygulamadan_kaldirildi(sahte_veri, depo, monkeypatch, google):
    """Uygulama tanıdıklara açılabilsin diye portföy yok: menüde yok, eski ?s=portfoy adresi Bugün'ü açar,
    portföy raporu Raporlar'da görünmez (sahip için de)."""
    from streamlit.testing.v1 import AppTest

    _giris(monkeypatch, "sahip@example.com" if google else None)
    at = _uygulama("🏠 Özet", google=google)
    at.query_params["s"] = "portfoy"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state["sayfa"] == "Bugün"
    assert not any("Portföy" in o for o in at.button_group(key="sayfa").options)
    assert "Portföyüm" not in _sayfa_metni(at) and "ZZZZ" not in _sayfa_metni(at)
    _sayfa_ac(at, "📄 Raporlar")
    at.run()
    assert not at.exception
    assert not any("Portföy" in str(o) for p in at.pills for o in p.options)


def test_hazir_veri_kacan_saat():
    """Zamanlama kaçarsa uygulama yedeği: son üretim saatinden (40 dk payla) beri çalışma yoksa o saat döner."""
    from datetime import datetime, timezone
    from src import hazir_veri as hv

    tr = hv.TR
    persembe_aksam = datetime(2026, 12, 10, 19, 40, tzinfo=tr)
    assert hv.kacan_saat(persembe_aksam, datetime(2026, 12, 10, 3, 35, tzinfo=timezone.utc)) == \
        datetime(2026, 12, 10, 18, 45, tzinfo=tr)                                # sabahki çalıştı, akşamki yok
    assert hv.kacan_saat(persembe_aksam, datetime(2026, 12, 10, 18, 50, tzinfo=tr)) is None
    assert hv.kacan_saat(datetime(2026, 12, 10, 19, 0, tzinfo=tr), None) == \
        datetime(2026, 12, 10, 6, 30, tzinfo=tr)                                 # 18:45 payı dolmadı
    cumartesi = datetime(2026, 12, 12, 12, 0, tzinfo=tr)
    assert hv.kacan_saat(cumartesi, datetime(2026, 12, 11, 18, 50, tzinfo=tr)) is None  # hafta sonu üretim yok
    assert hv.kacan_saat(cumartesi, datetime(2026, 12, 11, 6, 40, tzinfo=tr)) == datetime(2026, 12, 11, 18, 45, tzinfo=tr)
    assert hv.kacan_saat(datetime(2026, 12, 14, 7, 0, tzinfo=tr), datetime(2026, 12, 11, 18, 50, tzinfo=tr)) is None
    # başka işin saatleriyle: oranlar 06:00
    assert hv.kacan_saat(datetime(2026, 12, 11, 6, 45, tzinfo=tr), None, [(6, 0)]) == datetime(2026, 12, 11, 6, 0, tzinfo=tr)
    assert hv.kacan_saat(datetime(2026, 12, 11, 6, 30, tzinfo=tr), datetime(2026, 12, 10, 6, 5, tzinfo=tr),
                         [(6, 0)]) is None                                       # bugünkü payı dolmadı, dünkü çalıştı


def test_zamanlama_yedegi_sirayla_baslatir():
    """Kaçan işler sırayla: oranlar → hazır veri → denetim; önceki kaçmış ya da sürüyorsa sonraki bekler."""
    from datetime import datetime
    from src import hazir_veri as hv

    tr = hv.TR
    dun_aksam = {"durum": "completed", "zaman": datetime(2026, 12, 10, 19, 0, tzinfo=tr)}
    sabah = datetime(2026, 12, 11, 8, 37, tzinfo=tr)                              # 11.12: hiçbiri çalışmadı
    hepsi_kacti = {"oranlar.yml": dun_aksam, "hazir_veri.yml": dun_aksam, "denetim.yml": dun_aksam}
    assert hv.yedek_baslatilacaklar(sabah, hepsi_kacti) == [("oranlar.yml", datetime(2026, 12, 11, 6, 0, tzinfo=tr))]

    oranlar_suruyor = dict(hepsi_kacti, **{"oranlar.yml": {"durum": "in_progress", "zaman": sabah}})
    assert hv.yedek_baslatilacaklar(sabah, oranlar_suruyor) == []

    oranlar_bitti = dict(hepsi_kacti, **{"oranlar.yml": {"durum": "completed", "zaman": sabah}})
    assert hv.yedek_baslatilacaklar(sabah, oranlar_bitti) == \
        [("hazir_veri.yml", datetime(2026, 12, 11, 6, 30, tzinfo=tr))]

    paket_bitti = dict(oranlar_bitti, **{"hazir_veri.yml": {"durum": "completed", "zaman": sabah}})
    assert hv.yedek_baslatilacaklar(sabah, paket_bitti) == [("denetim.yml", datetime(2026, 12, 11, 7, 15, tzinfo=tr))]

    hepsi_calisti = dict(paket_bitti, **{"denetim.yml": {"durum": "completed", "zaman": sabah}})
    assert hv.yedek_baslatilacaklar(sabah, hepsi_calisti) == []

    # okunamayan iş başlatılmaz ve sonrakini bekletir; akşam paketi sabah oranları çalıştıysa bekletilmez
    assert hv.yedek_baslatilacaklar(sabah, dict(hepsi_kacti, **{"oranlar.yml": None})) == []
    aksam = datetime(2026, 12, 11, 19, 30, tzinfo=tr)
    assert hv.yedek_baslatilacaklar(aksam, hepsi_calisti) == \
        [("hazir_veri.yml", datetime(2026, 12, 11, 18, 45, tzinfo=tr))]
    # hafta sonu yeni saat yok: cuma akşam paketi de çalıştıysa başlatılacak iş kalmaz
    cuma_aksam = {"durum": "completed", "zaman": datetime(2026, 12, 11, 19, 0, tzinfo=tr)}
    assert hv.yedek_baslatilacaklar(datetime(2026, 12, 12, 12, 0, tzinfo=tr),
                                    dict(hepsi_calisti, **{"hazir_veri.yml": cuma_aksam})) == []


def test_zamanlayici_tum_saatleri_baslatir():
    """Saatler tek dosyada: her cron bir iş akışına eşlenmiş, eşlenen dosyalar var, başka dosyada zamanlama yok."""
    import re
    import yaml

    klasor = KOK / ".github" / "workflows"
    z = yaml.safe_load((klasor / "zamanlayici.yml").read_text(encoding="utf-8"))
    on = z.get(True) or z.get("on")
    cronlar = [c["cron"] for c in on["schedule"]]
    betik = z["jobs"]["baslat"]["steps"][0]["run"]
    eslesme = dict(re.findall(r'"([^"]+)"\)\s+isler="([^"]+)"', betik))
    assert set(cronlar) == set(eslesme) and len(cronlar) == len(set(cronlar))
    for isler in eslesme.values():
        for d in isler.split():
            assert (klasor / d).exists(), d
    for d in klasor.glob("*.yml"):
        if d.name != "zamanlayici.yml":
            icerik = yaml.safe_load(d.read_text(encoding="utf-8"))
            assert "schedule" not in (icerik.get(True) or icerik.get("on") or {}), d.name
    # uygulama yedeği aynı saatleri bekler
    from src import hazir_veri as hv
    for saat, dakika in hv.URETIM_SAATLERI:
        utc = f"{dakika} {saat - 3} * * 1-5"
        assert eslesme.get(utc) == "hazir_veri.yml", utc
    for t in hv.YEDEK_ISLER:
        for saat, dakika in t["saatler"]:
            utc = f"{dakika} {saat - 3} * * 1-5"
            assert t["is"] in eslesme.get(utc, "").split(), (t["is"], utc)


def test_ozet_kutulari_saatini_yazar_ve_tazele_dugmesi(sahte_veri):
    """Özet kutuları arka planda tazelenir; saat yazılır, yalnız kutuları yenileyen düğme hatasız çalışır."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    _ac(at, sayfa="Piyasa")
    assert "itibarıyla" in _sayfa_metni(at)
    at.button(key="piyasa_tazele").click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert "BIST 100" in "\n".join(m.value for m in at.markdown)


def test_surum_satiri_git_kodunu_ve_istanbul_saatini_yazar(monkeypatch):
    import subprocess
    import types

    import streamlit as st
    sys.path.insert(0, str(KOK))
    kaynak = (KOK / "streamlit_app.py").read_text(encoding="utf-8")
    bas = kaynak.index("@st.cache_data(ttl=60, show_spinner=False)\ndef surum_bilgisi")
    son = kaynak.index("def main() -> None:")
    ad_alani = {"__file__": str(KOK / "streamlit_app.py")}
    exec("from __future__ import annotations\nimport subprocess\nfrom datetime import datetime\n"
         "from pathlib import Path\nfrom zoneinfo import ZoneInfo\nimport streamlit as st\n"
         f"KOK = Path({str(KOK)!r})\n" + kaynak[bas:son], ad_alani)
    # 11.12.2026 13:20 UTC = 16:20 İstanbul
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="a989e83 1796995200\n"))
    st.cache_data.clear()
    assert ad_alani["surum_bilgisi"]() == ("a989e83", 1796995200.0)
    yazilan = []
    monkeypatch.setattr(st, "caption", yazilan.append)
    ad_alani["surum_satiri"]()
    assert yazilan == ["Sürüm a989e83 · son güncelleme 11.12.2026 16:20 (İstanbul)"]
    # git yoksa çökmeden dosya saatine düşer
    st.cache_data.clear()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("git")))
    kod, an = ad_alani["surum_bilgisi"]()
    assert kod == "" and an


def test_ozette_hisse_sepeti_ve_puanin_anlami(sahte_veri, monkeypatch):
    """Sepet takip listesinden canlı skorla; eski faktör ilk 10'u ayrı bölümde, sepete dahil değil."""
    from src import birlesik_strateji
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(birlesik_strateji, "hedef", lambda *a, **k: {
        "tarih": "2026-12-08", "reel_faiz": 0.02, "dagilim": {"hisse": 0.6, "altin": 0.2, "fon": 0.2},
        "kaynak": "takip",
        "hisseler": [{"kod": "AAAAA", "puan": 4.2, "bist30": True}, {"kod": "BBBBB", "puan": 4.6, "bist30": False}],
        "faktor_adaylari": [{"kod": "CCCCC", "puan": 0.845, "bist30": True},
                            {"kod": "AAAAA", "puan": 0.712, "bist30": True}]})
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    satirlar = {b.key: b.label for b in at.button if b.key and b.key.startswith("satir_dugme_sepet_")}
    assert list(satirlar) == ["satir_dugme_sepet_BBBBB", "satir_dugme_sepet_AAAAA"]   # canlı skoru yüksek olan üstte
    assert "**4,6**" in satirlar["satir_dugme_sepet_BBBBB"]
    assert "getiri bununla ölçülür" in metin and "<b>%10</b> kadarı; boş kalan <b>%80</b> fonda" in metin   # testteki pay
    assert "takip listesinden" in metin and "Faktör puanı yüksek, sepette olmayanlar" in metin and "Sepete dahil değil" in metin
    assert metin.index("Faktör puanı yüksek") < metin.index("CCCCC") and ("0,84" in metin or "0,85" in metin)
    assert "AAAAA" not in metin                                 # sepetteki hisse faktör bölümünde tekrar etmez
    _ac(at, sayfa="Listeler")
    assert not [b for b in at.button if (b.key or "").startswith("satir_dugme_sepet")]   # sepetin tek yeri Bugün
    _ac(at, sayfa="Piyasa")
    assert "%0 ile %5 arasındaysa hisseye %60" in _sayfa_metni(at)


def test_ozet_kutusu_eski_veride_renksiz_ve_tarihli(sahte_veri, monkeypatch):
    """Kaynak bugünün verisini vermediyse kutu kırmızı/yeşil boyanmaz; gri 'dd.mm verisi' etiketi çıkar."""
    from src import piyasa
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(piyasa, "ozet", lambda *a, **k: [
        {"ad": "BIST 100", "deger": 10795.2, "degisim_gun": -0.004},
        {"ad": "Gram altın", "deger": 6076.02, "degisim_gun": -0.033, "eski": True, "zaman": "2026-12-10"}])
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "10.795,20" in metin and "<span class='dusus'>−%0,4</span>" in metin
    assert "<span class='sonuk'>10.12 verisi</span>" in metin and "%3,3" not in metin


def test_raporlarda_alarm_tek_satir_tamami_katlanir(sahte_veri, monkeypatch):
    """ALARM.md raporun tamamını kırmızı kutuya basmaz: tek satır uyarı, tamamı katlanır bölümde."""
    from streamlit.testing.v1 import AppTest
    import os

    klasor = Path(os.environ["RAPOR_KLASORU"])
    (klasor / "ALARM.md").write_text("# Günlük makro kontrol\n\n**RİSK ALARMI:** Gram altın günlük -3.3% (eşik ±3%)\n\n"
                                     "| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    try:
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        at.session_state["sayfa"] = "📄 Raporlar"
        at.run()
        assert not at.exception, [e.message for e in at.exception]
        assert not at.error
        assert any("Sert hareket: Gram altın günlük -3.3% (eşik ±3%)" in w.value for w in at.warning)
        assert any(e.label == "Alarm raporunun tamamı" for e in at.expander)
        # Açılış ekranında da yalnız tek satır, dağılımı değiştirmediği söylenir
        _sayfa_ac(at, "🏠 Özet")
        at.run()
        assert "Bu uyarı öneriyi değiştirmez" in _sayfa_metni(at)
        # Sonraki makro kontrol alarmsızsa eski alarm Özet'te ve Raporlar'da görünmez (17.12.2026 Brent)
        (klasor / "ALARM.md").write_text("# Günlük makro kontrol – 2026-12-12\n\n**RİSK ALARMI:** Brent petrol "
                                         "günlük -5.6% (eşik ±5%)\n", encoding="utf-8")
        eski_makro = (klasor / "makro_son.md").read_text(encoding="utf-8")
        (klasor / "makro_son.md").write_text("# Günlük makro kontrol – 2026-12-16\n\nSert hareket yok.\n",
                                             encoding="utf-8")
        try:
            at.run()
            assert "<b>Sert hareket:</b>" not in _sayfa_metni(at) and "Brent petrol günlük" not in _sayfa_metni(at)
            _sayfa_ac(at, "📄 Raporlar")
            at.run()
            assert not any("Sert hareket" in w.value for w in at.warning)
        finally:
            (klasor / "makro_son.md").write_text(eski_makro, encoding="utf-8")
    finally:
        (klasor / "ALARM.md").unlink(missing_ok=True)


def test_yillik_fiyat_serisi_200_gunluk_ortalama():
    import numpy as np
    import streamlit_app as app
    gun = pd.bdate_range("2024-12-02", periods=520)
    df = pd.DataFrame({"Close": np.arange(1, 521, dtype=float)}, index=gun)
    seri = app.yillik_fiyat_serisi(df)
    assert seri["tarih"].min() > gun[-1] - pd.DateOffset(years=1) and len(seri) < 270
    assert seri["ort200"].notna().all()  # 2 yıllık veriyle son 1 yılın her günü dolu
    assert seri["ort200"].iloc[-1] == pytest.approx(np.arange(321, 521).mean())
    kisa = app.yillik_fiyat_serisi(df.iloc[:50])
    assert len(kisa) == 50 and kisa["ort200"].isna().all()
    assert app.yillik_fiyat_serisi(None) is None and app.yillik_fiyat_serisi(df.iloc[:1]) is None
    assert app.yillik_fiyat_serisi(pd.DataFrame()) is None


def test_hacim_serisi_son_3_ay_yon_ve_20_gunluk_ortalama():
    import numpy as np
    import streamlit_app as app
    gun = pd.bdate_range("2025-06-02", periods=300)
    kapanis = 10 + np.sin(np.arange(300))
    df = pd.DataFrame({"Close": kapanis, "Volume": np.arange(1, 301, dtype=float) * 1000}, index=gun)
    seri = app.hacim_serisi(df)
    assert seri["tarih"].min() > gun[-1] - pd.DateOffset(months=3)
    assert seri["ort20"].notna().all()  # ortalama pencere öncesindeki günlerle hesaplanır
    assert seri["ort20"].iloc[-1] == pytest.approx(np.arange(281, 301).mean() * 1000)
    son_yon = "Yükseliş" if kapanis[-1] >= kapanis[-2] else "Düşüş"
    assert seri["yon"].iloc[-1] == son_yon and set(seri["yon"]) <= {"Yükseliş", "Düşüş"}
    assert app.hacim_serisi(df[["Close"]]) is None and app.hacim_serisi(None) is None
    assert app._hacim_yazisi(2_500_000) == "2,5 mn"


def test_hacim_yorumu_seviye_ve_trend():
    import numpy as np
    import streamlit_app as app
    gun = pd.bdate_range("2026-01-02", periods=200)
    kapanis = pd.Series(10.0, index=gun)
    hacim = pd.Series(1_000_000.0, index=gun)
    sabit = app.hacim_yorumu(pd.DataFrame({"Close": kapanis, "Volume": hacim}))
    assert sabit.startswith("Son gün hacmi ortalamanın 1,0 katı: normal.") and "aynı düzeyde" in sabit
    h = hacim.copy()
    h.iloc[-1] = 3_000_000  # ortalama (19 x 1 mn + 3 mn) / 20 = 1,1 mn -> 2,7 kat
    assert "çok yüksek" in app.hacim_yorumu(pd.DataFrame({"Close": kapanis, "Volume": h}))
    artan = hacim.copy()
    artan[artan.index > gun[-1] - pd.DateOffset(months=3)] = 2_000_000
    assert "artıyor (önceki 3 aya göre %100 fazla)" in app.hacim_yorumu(pd.DataFrame({"Close": kapanis, "Volume": artan}))
    dusuk = hacim.copy()
    dusuk.iloc[-1] = 300_000
    assert ": düşük." in app.hacim_yorumu(pd.DataFrame({"Close": kapanis, "Volume": dusuk}))
    assert app.hacim_yorumu(None) is None


def test_hacim_ust_sinir_dev_gunleri_keser():
    import numpy as np
    import streamlit_app as app
    seri = pd.DataFrame({"hacim": [1e6] * 60 + [50e6], "ort20": [1e6] * 61})
    assert app.hacim_ust_sinir(seri) < 5e6


def test_hisse_sayfasinda_yillik_fiyat_grafigi(sahte_veri, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from src import veri

    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "THYAO"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    metin = _sayfa_metni(at)
    assert "son 1 yıl" in metin and "200 günlük ortalama için yeterli fiyat geçmişi yok" in metin

    # Fiyat geçmişi alınamazsa kısa not, hata yok
    eski = veri.fiyat_gecmisi

    def iki_yil_yok(kod, periyot="5y", onbellek=True):
        if periyot == "2y":
            raise RuntimeError("veri yok")
        return eski(kod, periyot, onbellek)

    monkeypatch.setattr(veri, "fiyat_gecmisi", iki_yil_yok)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "PGSUS"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert "fiyat geçmişi şu an alınamadı" in _sayfa_metni(at)


def test_canli_liste_simdi_yenile(sahte_veri, kriter_listesi_sahte, tmp_path, monkeypatch):
    """Listeler > Takip listesi: canlı liste 'Şimdi yenile' ile tüm BIST taramasından kurulur; kayıtlı sepet ayrı etiketli kalır."""
    from streamlit.testing.v1 import AppTest

    import streamlit as st
    from src import canli_takip, tarama

    tarama_df = pd.DataFrame({"kod": ["THYAO", "ASELS", "BIMAS"], "bolum": ["BIST 100"] * 3,
                              "skor": [4.2, 3.9, 3.1], "kapanis": [300.0, 150.0, 500.0],
                              "deger_tuzagi": [False] * 3})
    monkeypatch.setattr(tarama, "evren_taramasi", lambda *a, **k: (tarama_df.copy(), None))
    monkeypatch.setattr(tarama, "kap_ekle", lambda df: df.assign(tedbir=False))
    monkeypatch.setattr(canli_takip, "etiket_bulucu", lambda: (lambda k: "Düşen bıçak" if k == "ASELS" else None, {}))
    monkeypatch.setattr(canli_takip, "CANLI", tmp_path / "canli.json")
    st.cache_resource.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=120)
    at.session_state["sayfa"] = "Listeler"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any(e.label.startswith("Canlı liste") for e in at.expander)
    assert any("Henüz yenilenmedi" in c.value for c in at.caption)
    at.button(key="canli_yenile").click().run()
    assert not at.exception, [e.message for e in at.exception]
    v = canli_takip.canli_oku()
    assert [u["kod"] for u in v["kalan"]] == ["THYAO"] and [u["kod"] for u in v["cikan"]] == ["ASELS"]
    assert any(c.value.startswith("Canlı · ") for c in at.caption)
    st.cache_resource.clear()


def test_rapor_ayristir_ozet_ustte_bolumler_ayri():
    import importlib
    app = importlib.import_module("streamlit_app")
    metin = ("# Birleşik strateji (12.12.2026)\n\n**Mod:** Birleşik strateji ·\n"
             "**Son dengeleme:** 01.07.2026 · **Sonraki dengeleme:** Ocak 2027\n\n"
             "Dağılım **%60 hisse**.\n\n## Hisse tarafı\n\n### Alt başlık\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
             "## Getiri\n\nMetin.\nBilgi amaçlıdır, yatırım tavsiyesi değildir.\n")
    p = app.rapor_ayristir(metin)
    assert p["anahtarlar"][0] == ("Mod", "Birleşik strateji") and len(p["anahtarlar"]) == 3
    assert p["ozet"] == "Dağılım **%60 hisse**."
    assert [b for b, _ in p["bolumler"]] == ["Hisse tarafı", "Getiri"]
    assert "**Alt başlık**" in p["bolumler"][0][1] and "| 1 | 2 |" in p["bolumler"][0][1]
    assert "tavsiyesi" in p["not"] and "tavsiyesi" not in p["bolumler"][1][1]
    # başlıksız düz rapor: metin özet olarak kalır
    assert app.rapor_ayristir("# X\n\nRisk sakin.\n")["ozet"] == "Risk sakin."


def test_izleme_tablosu():
    import streamlit_app as app

    t = app.izleme_tablosu({"tarih": "2027-01-04", "kurallar": [
        {"kural": "M2 ilk 10", "baslangic": "2026-12-10", "kalan_ay": 11, "getiri": 0.052, "bist": 0.03,
         "canli_skor": None}]})
    assert list(t.columns) == ["Kural", "Başlangıç", "Getiri", "Canlı karşılığı", "BIST 100", "Kalan ay"]
    assert t.iloc[0]["Başlangıç"] == "10.12.2026" and t.iloc[0]["Getiri"] == "+%5,2" and t.iloc[0]["Canlı karşılığı"] == "–"


def test_aday_kural_sayilari():
    import streamlit_app as app

    say = app.kural_sayilari([{"hisseler": [{"kod": "A"}, {"kod": "B"}]}, {"hisseler": [{"kod": "A"}]}])
    assert say == {"A": 2, "B": 1}


def test_grafiklerde_baloncuk_kapali(monkeypatch):
    """Telefonda baloncuk kaydırınca ekranda kalıyordu: grafik_goster her işaretin baloncuğunu kapatır (13.12.2026)."""
    import altair as alt
    import pandas as pd
    import streamlit_app as app

    yakalanan = {}
    monkeypatch.setattr(app.st, "vega_lite_chart", lambda spec, **k: yakalanan.update(spec=spec))
    df = pd.DataFrame({"donem": ["2025Q4", "2026Q1"], "v": [1.0, 2.0], "etiket": ["a", "b"]})
    x = alt.X("donem:N")
    cubuk = alt.Chart(df).mark_bar().encode(x=x, y="v:Q", tooltip=["donem", "v"])
    app.grafik_goster(alt.layer(cubuk, *app.dokun_katmanlari(df, x, "donem")))
    spec = yakalanan["spec"]
    assert all(k["mark"]["tooltip"] is None for k in spec["layer"])
    assert all("tooltip" not in (k.get("encoding") or {}) for k in spec["layer"])
    assert spec["config"]["mark"]["tooltip"] is None


def test_dususte_dayananlar_sekmesi(sahte_veri):
    """Hesap haftalık işte (src/dusus_dayanim); sekme yalnız raporlar/dusus_dayanim.json'u gösterir."""
    from streamlit.testing.v1 import AppTest
    import json as _json
    import os

    v = {"tarih": "2026-12-13", "son_hafta": "2026-12-11", "endeks_son": 9500.0, "endeks_degisim": -0.2,
         "donem": {"zirve": "2026-07-03", "dip": "2026-10-02", "sinyal": None, "suren": True, "derinlik": -0.2,
                   "toparlanma_esigi": 9900.0, "esige_kalan": 0.042},
         "hisseler": [{"kod": "THYAO", "degisim": -0.05, "goreceli": 0.15, "sira": 1, "secili": True},
                      {"kod": "ASELS", "degisim": -0.30, "goreceli": -0.10, "sira": 2, "secili": False}]}
    yol = Path(os.environ["RAPOR_KLASORU"]) / "dusus_dayanim.json"
    yol.write_text(_json.dumps(v), encoding="utf-8")
    try:
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        at.session_state["sayfa"] = "🛡️ Düşüşte dayananlar"
        at.run()
        assert not at.exception, [e.message for e in at.exception]
        assert "Süren düşüş" in _sayfa_metni(at)
        metin = _sayfa_metni(at)
        assert "<b>THYAO</b></td><td><span class='dusus'>−%5,0" in metin and "<b>ASELS</b>" not in metin   # yalnız seçilenler
        assert any("ASELS" in set(t.value.get("Hisse", [])) for t in at.dataframe)   # hepsi açıklamada
    finally:
        yol.unlink()


def _fon(kod, **d):
    return {"kod": kod, "ad": f"{kod} PORTFÖY <FON>", "uygun": True, "neden": "", "oneri": False, "puan": 50.0, "ucret": 1.5,
            "buyukluk": 4e9, "net_1y": 0.343, "net_3y": 0.403, "dalgalanma": 0.0017, "kotu_hafta": 0.005, "ozel_ks_pay": 0.62, **d}


def test_fonlar_sayfasi(sahte_veri):
    """Hesap haftalık işte (src/fonlar); sayfa yalnız raporlar/fonlar.json'u gösterir. Altın kovası 22.12.2026'da kalktı."""
    from streamlit.testing.v1 import AppTest
    import json as _json
    import os

    akran = {"tur": "akran", "kiyas": "Benzer fonların ortası", "stopaj": 0.175, "tarih": "2026-12-21"}
    v = {"surum": 2, "tarih": "2026-12-21", "yil": 3, "bekletilen": {},
         "endeks_hisseleri": {"XU030": ["AKBNK", "ASELS"], "tarih": "2026-12-21"},
         "dizin": {"tarih": "2026-12-21", "fonlar": {"SRB": {"n": "serbest"}, "PRP": {"n": "para", "ad": "X PORTFÖY <PARA>", "u": 1.4, "v": [["faizli araçlar", 98]]}}},
         "elindeki": {"kod": "KTV", "uygun": True, "neden": "", "daha_iyi": ["UCUZ", "BENZER"]},
         "kovalar": {
             "kira": {**akran, "ad": "Kira sertifikası fonu", "fonlar": [
                 _fon("BENZER", ucret=1.0, net_1y=0.36, oneri=True, puan=70.0), *[_fon(f"K{i}", puan=60.0 - i) for i in range(6)],
                 _fon("KTV", puan=40.0), _fon("PAHALI", uygun=False, neden="ücreti yüksek", ucret=2.4, puan=None)]},
             "katilim": {**akran, "tarih": "2026-12-14", "ad": "Katılım para piyasası fonu",
                         "fonlar": [_fon("UCUZ", ucret=0.4, net_1y=0.373, ozel_ks_pay=0.02, oneri=True)]},
             "hisse_aktif": {"tur": "aktif", "ad": "Hisse seçen fonlar", "kiyas": "BIST 100 (temettü dahil)", "stopaj": 0.0,
                             "tarih": "2026-12-21", "fonlar": [_fon("SECEN", uygun=False, neden="fon küçük", kotu_donem=0.01)]},
             "degisken": {"tur": "karisim", "ad": "Değişken ve karma fon", "kiyas": "Aynı karışımın kendisi", "stopaj": 0.175, "tarih": "2026-12-21",
                          "fonlar": [_fon("KRM", ucret=2.75, kotu_donem=-0.004, tutarlilik=0.6, takip_fark=0.012, faizli_pay=0.64, oneri=True, puan=55.0,
                                          karisim={"hisse": 0.55, "para": 0.43, "dolar": 0.02}, varlik=[["faizli araçlar", 64], ["hisse", 36]]),
                                     _fon("ELN", uygun=False, neden="ücreti yüksek", ucret=3.2, puan=None, varlik=[["hisse", 90]])]},
             "bist30": {"tur": "endeks", "ad": "BIST 30 endeks fonu", "kiyas": "BIST 30 (temettü dahil)", "stopaj": 0.0,
                        "tarih": "2026-12-21", "fonlar": [
                            _fon("AAA30", byf=True, ucret=0.25, ucret_yaklasik=True, takip_fark=-0.007, oneri=True,
                                 icerik={"ay": "2026-11", "yayin": "02.12.2026 16:32:56", "bildirim": "1",
                                         "hisseler": [{"kod": "ASELS", "oran": 0.1342}, {"kod": "TUPRS", "oran": 0.1167}]}),
                            _fon("BBB", takip_fark=0.01, icerik={"hata": "raporun biçimi okunamadı"})]}}}
    yol = Path(os.environ["RAPOR_KLASORU"]) / "fonlar.json"
    yol.write_text(_json.dumps(v), encoding="utf-8")
    try:
        at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
        at.session_state["sayfa"] = "💼 Fonlar"
        at.run()
        assert not at.exception, [e.message for e in at.exception]
        metin = _sayfa_metni(at)
        assert ">Altın fonu" not in metin and metin.index("Elinizdeki fon: KTV") < metin.index(">Kira sertifikası fonu")
        assert "100.000 TL'de vergi sonrası <b>3.000 TL</b>" in metin and "repo, mevduat ve tahvil yok" in metin
        assert "Öne çıkan <b>BENZER</b>" in metin and "<b>BENZER</b> ★ <span class='sonuk'>70</span>" in metin and "&lt;FON&gt;" in metin
        assert "Şu karışım gibi hareket etti: %55 BIST 100, %43 para piyasası; ona göre" in metin and "<td>%64</td>" in metin
        assert "<b>KTV</b> <span class='sonuk'>40</span> <span class='simdi'>sizde</span>" in metin           # sırası geride olsa da açıkta
        assert "≈%0,25" in metin and "**Ücreti yüksek:** PAHALI" in metin and "**Fon küçük:** SECEN" in metin
        assert "Bu türde bütün ölçütleri geçen fon yok" in metin and "Bu tür 14.12.2026 verisiyle" in metin
        assert any("Kasım 2026 sonu, 2 hisse, fon değerinin %25" in m.value for m in at.markdown)
        assert any("okunamadı" in m.value for m in at.markdown)
        # kodla arama: puanlı, elenen, puanlanmayan, olmayan
        for kod, bekle in {"krm": ["Puanı <b>55</b> / 100, elemeyi geçen 1 fon içinde 1. sırada", "Zayıf yanı: ücreti yılda %2,75", "12 / 40", "dağılımı: %64 faizli araçlar, %36 hisse"],
                           "ELN": ["Elendi:</span> ücreti yüksek (%3,20, sınır %3,00)", "%90 hisse"], "ucuz": ["Puanı <b>50</b>", "Sakinlik"],
                           "SECEN": ["Elendi:</span> fon küçük"], "SRB": ["puanlanmıyor", "Serbest, özel ya da kaldıraçlı"],
                           "PRP": ["Faizli para piyasası fonu", "X PORTFÖY &lt;PARA&gt;", "%98 faizli araçlar"], "<b>": ["listede yok"]}.items():
            at.text_input(key="fon_ara").set_value(kod).run()
            assert not at.exception, (kod, [e.message for e in at.exception])
            m = _sayfa_metni(at)
            assert all(b in m for b in bekle), (kod, [b for b in bekle if b not in m])
        # harfle arama: o harfle başlayanlar grup grup, dokununca fon açılır
        at.text_input(key="fon_ara").set_value("s").run()
        assert not at.exception and "listede yok" not in _sayfa_metni(at)
        gruplar = {b.key: list(b.options) for b in at.get("button_group") if (b.key or "").startswith("fon_liste_")}
        assert "SECEN" in gruplar["fon_liste_elenen"] and gruplar["fon_liste_puansiz"] == ["SRB"], gruplar
        at.button_group(key="fon_liste_puansiz").set_value("SRB").run()
        assert not at.exception and at.text_input(key="fon_ara").value == "SRB" and "Serbest, özel ya da kaldıraçlı" in _sayfa_metni(at)
        at.text_input(key="fon_ara").set_value("").run()
        # eski biçim (21.12.2026) ya da dosya yokken depodaki ilk sonuç gösterilir, sayfa çökmez
        yol.write_text(_json.dumps({"tarih": "2026-12-21", "kovalar": {"altin": {"ad": "Altın fonu", "fonlar": []}}}), encoding="utf-8")
        at.run()
        assert not at.exception and "Altın fonu" not in _sayfa_metni(at)
    finally:
        yol.unlink()


def test_ozet_telefon_duzeni_onemli_satirlar_ustte(sahte_veri, monkeypatch, sahte_raporlar):
    """22.12.2026 sade düzen: Bugün'de yalnız kart ve üç satır; eski Özet'in geri kalanı alt sayfalarda."""
    import json
    from src import birlesik_strateji, piyasa
    from streamlit.testing.v1 import AppTest

    kutular = [{"ad": ad, "grup": "x", "deger": 100.0, "degisim_gun": 0.01}
               for ad in ("BIST 100", "Dolar/TL", "Gram altın", "Gram gümüş", "Brent petrol ($)")]
    monkeypatch.setattr(piyasa, "ozet", lambda *a, **k: kutular)
    monkeypatch.setattr(birlesik_strateji, "hedef", lambda *a, **k: {
        "tarih": "2026-12-08", "reel_faiz": 0.02, "dagilim": {"hisse": 0.6, "altin": 0.2, "fon": 0.2},
        "kaynak": "takip", "hisseler": [{"kod": "AAAAA", "puan": 4.2, "bist30": True}],
        "faktor_adaylari": [{"kod": "CCCCC", "puan": 0.845, "bist30": True}]})
    (sahte_raporlar / "piyasa_degerleme.json").write_text(json.dumps({
        "bugun": {"tarih": "2026-12-15", "fk": 8.8, "pddd": 0.99, "n": 100},
        "kiyas": {"fk": {"yuzdelik_10y": 0.5, "ortanca_10y": 9.0, "ifade": "geçmişinin olağan aralığında"},
                  "pddd": {"yuzdelik_10y": 0.01, "ortanca_10y": 1.6, "ifade": "geçmişine göre ucuz"}}}),
        encoding="utf-8")
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    _ac(at)
    # Bugün: kart, sepet, takip, piyasa özeti; hepsi açık ve bu sırada
    metin = _sayfa_metni(at)
    sira = [metin.index(x) for x in ("class='kart karar'", ">Hisseye giriş işaretleri<", ">Kâğıt üzerindeki strateji<", ">Kâğıt sepet<", ">Takip ettiklerimde yeni<", ">Piyasa özeti<")]
    assert sira == sorted(sira)
    assert any((b.key or "") == "satir_dugme_sepet_AAAAA" for b in at.button)
    ust = metin[metin.index(">Piyasa özeti<"):]
    assert "BIST 100" in ust and "Gram altın" in ust and "Brent" not in ust
    # Ayrıntı Piyasa'da: değerleme tablosu, reel faiz bantları, beklenti takvimi
    _ac(at, sayfa="Piyasa")
    metin = _sayfa_metni(at)
    assert "<td>F/K</td><td><b>8,8</b></td><td>9,0</td><td>olağan</td>" in metin
    assert "<td>PD/DD</td><td><b>0,99</b></td><td>1,60</td><td>ucuz</td>" in metin
    assert metin.count("Piyasa değerlemesi (en likit 100") == 1 and "Brent" not in metin
    for baslik in ("Endeksler", "Faiz ve dağılım", "Reel faiz nereye gidiyor", "Piyasa pahalı mı", "Neden düştü / yükseldi",
                   "Dünya piyasaları"):
        assert metin.count(f">{baslik}<") == 1, baslik


def test_islem_gormeyen_hisse_aciklama_gosterir(sahte_veri, monkeypatch):
    """ADBNK gibi işlem görmeyen kod (eski bağlantı, adres) "invalid symbol" hatası yerine açıklama gösterir."""
    from src import hazir_veri as hv
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(hv, "islem_gormuyor", lambda kod, kume: str(kod).upper() == "ADBNK")
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "🔎 Hisse"
    at.session_state["sorgu_kodu"] = "ADBNK"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("ADBNK borsada işlem görmüyor" in i.value for i in at.info)
    assert not at.error


def _bildirim_deposu(monkeypatch):
    """Gizli depo yerine bellekte dosyalar."""
    from src import portfoy_kayit as pk, sirket_raporu as sr

    dosyalar = {}

    class Depo:
        def __init__(self, token, repo, dal="main", yol=""):
            self.token, self.repo, self.dal, self.yol = token, repo, dal, yol

        def ham_oku(self):
            return dosyalar.get(self.yol), "sha" if self.yol in dosyalar else None

        def ham_yaz(self, metin, sha, mesaj):
            dosyalar[self.yol] = metin
            return "sha"
    monkeypatch.setattr(pk, "GitHubDeposu", Depo)
    return dosyalar


def test_bildirimler_sayfasi_ekle_cikar_ve_kurulum(sahte_veri, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from src import portfoy_kayit as pk

    dosyalar = _bildirim_deposu(monkeypatch)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.secrets["GITHUB_TOKEN"] = "sahte"
    at.session_state["sayfa"] = "🔔 Bildirimler"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    kod = pk.bildirim_ayristir(dosyalar[pk.BILDIRIM_YOL])["kod"]
    assert kod and any(kod == c.value for c in at.code)            # eşleşme kodu ekranda ve gizli dosyada aynı
    assert any("TELEGRAM_BOT_TOKEN" in m.value for m in at.markdown)
    # hisse sayfasındaki düğmeyle ekle
    at.session_state["sorgu_kodu"] = "THYAO"
    _sayfa_ac(at, "🔎 Hisse")
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    at.button(key="bil_rapor_THYAO").click().run()
    a = pk.bildirim_ayristir(dosyalar[pk.BILDIRIM_YOL])
    assert a["hisseler"] == ["THYAO"] and a["kod"] == kod
    # sayfadan eşik ve çıkarma
    _sayfa_ac(at, "🔔 Bildirimler")
    at.run()
    at.slider(key="bildirim_esik").set_value(7.0).run()
    at.button(key="bil_sil_THYAO").click().run()
    assert not at.exception, [e.message for e in at.exception]
    a = pk.bildirim_ayristir(dosyalar[pk.BILDIRIM_YOL])
    assert a["hisseler"] == [] and a["esik"] == 7.0


def test_ozet_gun_hareketleri_ve_veri_sagligi(sahte_veri, monkeypatch):
    from datetime import date
    from streamlit.testing.v1 import AppTest
    from src import gun_hareketleri as gh

    import streamlit as st
    st.cache_data.clear()   # önceki testin "alınamadı" sonucu 5 dk önbellekte kalır
    monkeypatch.setattr(gh, "cek", lambda: pd.DataFrame(
        {"fiyat": [10.0, 20.0], "degisim": [0.0998, -0.051], "islem_tl": [5e6, 2e6], "gun": [date(2026, 12, 21)] * 2}, index=["YUKSL", "DUSEN"]))
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    _ac(at, sayfa="Listeler")
    metin = _sayfa_metni(at)
    assert metin.index("En çok yükselen 10") < metin.index("YUKSL") < metin.index("En çok düşen 10") < metin.index("DUSEN")
    assert "+%10,0" in metin and "−%5,1" in metin
    _ac(at, sayfa="Diğer", alt_sayfa="veri")
    assert "<th>Son güncelleme</th>" in _sayfa_metni(at) and "Fonlar" in _sayfa_metni(at)
    assert any("veri kaynağı" in m.value for m in at.markdown)


def test_izleme_puansiz_kiyas_satiri(sahte_veri, sahte_raporlar):
    import json
    from streamlit.testing.v1 import AppTest

    (sahte_raporlar / "izleme.json").write_text(json.dumps({
        "tarih": "2027-02-04", "kurallar": [{"kural": "M2 ilk 10", "baslangic": "2026-12-10", "getiri": 0.1, "kalan_ay": 10}], "hisseler": [],
        "esit_agirlik": {"kural": "Puansız eşit ağırlıklı 10 hisse", "donem": 1, "getiri": 0.05, "alt": -0.02, "ust": 0.12, "sepet": 0.06,
                         "sepet_yuzdelik": 0.6, "durum": "Ara sonuç"}}), encoding="utf-8")
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.session_state["sayfa"] = "📄 Raporlar"
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("Puansız eşit ağırlıklı 10 hisse" in m.value and "%60'inden iyi" in m.value for m in at.markdown)


def test_geri_alim_satiri_eksigi_nedeniyle_yazar():
    import streamlit_app as app

    p = {"kod": "GARAN", "bas": None, "karar": "2026-11-03", "alim_nominal": 1.0, "alim_tl": 7.7229e9, "alim_oran": 1.29985, "limit_tl": 11e9,
         "bitis": None, "sure_ay": None, "son_alim": "2026-12-18", "eksik": {}}
    assert app._geri_alim_satiri(p) == ["<b>GARAN</b><br><small>03.11.26</small>", "<b>7,7 mr</b> TL<br><small>sermayenin %1,30</small>",
                                        "11,0 mr TL<br><small>yazmıyor</small>", "18.12.26"]
    s = app._geri_alim_satiri({**p, "alim_tl": None, "sure_ay": 36, "sinir_asildi": True, "eksik": {"alim_tl": "fiyat yok"}})
    assert "fiyat yok" in s[1] and "aşmış" in s[2] and "süre 3 yıl" in s[2]
    s = app._geri_alim_satiri({**p, "alim_nominal": 0, "alim_tl": 0, "alim_oran": 0, "son_alim": None, "bitis": "2027-12-31"})
    assert s[1] == "henüz yok" and s[2].endswith("<small>31.12.27</small>") and s[3] == "–"


def test_anlasma_kari_hucresi():
    import importlib
    app = importlib.import_module("streamlit_app")
    from src import anlasma_kari as ak
    h = lambda tutar, **o: app._anlasma_kari_hucresi(tutar, o)
    assert h(903.9e6, alt=0.0586, ust=0.1617).startswith("<b>53–146 mn TL</b><br><small>oran %6–16</small>")
    assert h(5e9, alt=0.1, ust=0.3).startswith("<b>0,5–1,5 mr TL</b>")
    assert h(2e10, alt=0.001, ust=0.1).startswith("<b>20 mn–2,0 mr TL</b>")
    assert h(1e9, alt=0.2, ust=0.2, kisa_ay=9) == "<b>200 mn TL</b><br><small>oran %20 (9 ay)</small>"
    assert "−50 mn ile 120 mn TL arası" in h(1e9, alt=-0.05, ust=0.12) and "oran %−5 ile 12" in h(1e9, alt=-0.05, ust=0.12)
    assert h(1e9, neden=ak.OYNAK, zarar=-2e6, zarar_ay=12) == f"–<br><small>{ak.OYNAK}</small><br><small class='uyarirenk'>1 yılda 2,0 mn zarar</small>"
    assert ak.RAPOR_YOK in app._anlasma_kari_hucresi(1e9, None)


def test_hisse_anlasma_notu_olcum_sonucunu_soyler(sahte_veri, monkeypatch):
    import datetime as dt

    import streamlit as st
    import streamlit_app as app

    from src import kap_anlasma as ka

    gun = (dt.date.today() - dt.timedelta(days=5)).isoformat()
    monkeypatch.setattr(ka, "oku", lambda *a, **k: pd.DataFrame([{
        "no": "201", "tarih": gun, "saat": "10:00", "kod": "THYAO", "baslik": "Yeni İş İlişkisi", "tur": "Yeni iş ilişkisi", "tutar": 2e8,
        "para": "TL", "tutar_tl": 2e8, "oran": 0.08, "durum": "tamam", "kontrol": "temiz", "asama": "imzali"}]))
    st.cache_data.clear()
    yazi = [c.value for c in _hisse_uygulamasi().caption]
    assert yazi.count(app.ANLASMA_OLCUMU) == 1 and not any("Fiyat etkisi test edilmedi" in y for y in yazi)
    assert "365 anlaşma" in app.ANLASMA_OLCUMU and app.ANLASMA_OLCUMU.count("%42") == 2 and "%5'ini geçen" in app.ANLASMA_OLCUMU


def test_listeler_buyuk_anlasmalar(sahte_veri, monkeypatch):
    import datetime as dt

    import streamlit as st
    from streamlit.testing.v1 import AppTest

    from src import kap_anlasma as ka

    gun = dt.date.today() - dt.timedelta(days=5)

    def satir(no, kod, oran, **ek):
        return {"no": str(no), "tarih": gun.isoformat(), "saat": "10:00", "kod": kod, "baslik": "Yeni İş İlişkisi", "tutar": 1e6 * no,
                "para": "TL", "tutar_tl": 1e6 * no, "oran": oran, "durum": "tamam", "kontrol": "temiz", "asama": "imzali", **ek}
    df = pd.DataFrame([satir(101, "BUYUK", 0.862), satir(102, "IHALE", 0.071, asama="ihale"), satir(103, "KUCUK", 0.04),
                       satir(104, "ORTAK", 0.675, kontrol="ortaklik"), satir(105, "YAZIK", None, durum="tutar_yok", kontrol=None)])
    monkeypatch.setattr(ka, "oku", lambda *a, **k: df)
    monkeypatch.setattr(ka, "son_tarama", lambda *a, **k: gun.isoformat())
    from src import anlasma_kari as ak
    monkeypatch.setattr(ak, "oranlar", lambda kodlar, **k: {"BUYUK": {"alt": 0.0586, "ust": 0.1617, "zarar": -133e6, "zarar_ay": 9},
                                                            "IHALE": {"neden": ak.FINANS}})
    st.cache_data.clear()
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    _ac(at, sayfa="Listeler")
    tablolar = [m.value for m in at.markdown if "Bildirim/10" in m.value]
    assert len(tablolar) == 2
    asil, disarida = tablolar
    assert "%86" in asil and "%7,1" in asil and "ihale, henüz sözleşme yok" in asil and asil.index("BUYUK") < asil.index("IHALE")
    assert "ORTAK" not in asil and "KUCUK" not in asil and "ORTAK" in disarida and "%67" not in disarida
    assert "Tahmini<br>brüt kâr" in asil and "5,9–16 mn TL" in asil and "oran %6–16" in asil and "9 ayda 133 mn zarar" in asil
    assert "–<br><small>" + ak.FINANS in asil and "brüt" not in disarida
    yazi = " ".join(c.value for c in at.caption)
    assert "Şirketler işin kârını açıklamaz" in yazi
    assert "Tutar cirodur, kâr değildir" in yazi and "Büyük anlaşma tek başına alım nedeni değil" in yazi and "ölçülmedi" not in yazi and "1 bildirimde tutar yazmıyor" in yazi
    monkeypatch.setattr(ka, "son_tarama", lambda *a, **k: None)      # kayıt yoksa boş tablo "anlaşma yok" gibi görünmesin
    st.cache_data.clear()
    at.run()
    assert any("Henüz hesaplanmadı (hafta içi her akşam" in c.value for c in at.caption)


def test_kor_bilanco_sorusu_cevabi_ve_kaydi(sahte_veri, monkeypatch):
    """Ad ve yıl cevaptan önce sayfada yok; karar ve gerekçe seçilince açılır, cevap gizli depodaki dosyaya yazılır."""
    from streamlit.testing.v1 import AppTest

    from src import kor_bilanco as kb, portfoy_kayit as pk

    class Depo:
        metin, yol = None, None

        def __init__(self, token, repo, dal="main", yol=""):
            self.yol = yol

        def ham_oku(self):
            return (Depo.metin if "kor_bilanco" in self.yol else None), "sha"

        def ham_yaz(self, metin, sha, mesaj):
            Depo.metin, Depo.yol = metin, self.yol
            return "sha2"
    ilk = kb.oku()["sorular"][0]
    Depo.metin = kb.metin([{"soru": kb.oku()["sorular"][1]["id"], "karar": kb.AL, "neden": "borc", "tarih": "2026-12-29"}])     # başka cihazdan
    monkeypatch.setattr(pk, "GitHubDeposu", Depo)
    at = AppTest.from_file(str(KOK / "streamlit_app.py"), default_timeout=60)
    at.secrets["GITHUB_TOKEN"] = "x"
    _ac(at, sayfa="Diğer", alt_sayfa="kor")
    yazi = lambda: " ".join(m.value for m in (*at.markdown, *at.caption))
    assert "2 / 10" in yazi() and ilk["cevap"]["ad"] not in yazi() and ilk["cevap"]["no"] not in yazi()
    assert not [b for b in at.button if b.label == "Cevabı aç"]
    at.pills(key=f"kor_karar_{ilk['id']}").set_value(kb.ALMA).run()
    at.pills(key=f"kor_neden_{ilk['id']}").set_value("borc").run()
    next(b for b in at.button if b.label == "Cevabı aç").click().run()
    assert not at.exception and ilk["cevap"]["ad"] in yazi() and "Sonraki 12 ay" in yazi() and "2 karar" in yazi()
    kayit = kb.ayristir(Depo.metin)
    assert Depo.yol == kb.KAYIT_YOL and [c["soru"] for c in kayit] == [kb.oku()["sorular"][1]["id"], ilk["id"]] and kayit[1]["karar"] == kb.ALMA
    next(b for b in at.button if b.label == "Sıradaki soru").click().run()
    assert not at.exception and "3 / 10" in yazi() and ilk["cevap"]["ad"] not in yazi()
