"""Bilanço analistinin her kuralı: küçük elle kurulmuş bilançolar, beklenen cümle ve yön (ağ yok)."""
from datetime import date, datetime
from pathlib import Path

import pytest

from src import bilanco_analisti as ba

BUGUN = date(2026, 12, 22)
SIFIR = dict.fromkeys(("finans_brut", "pazarlama", "genel_yonetim", "arge", "diger_gelir", "diger_gider", "yat_gelir",
                       "yat_gider", "istirak", "fin_gelir", "fin_gider", "parasal"), 0.0)


def akim(satis=1000.0, brut=300.0, net=100.0, vo=None, cfo=None, amortisman=None, **ek):
    d = SIFIR | {"satis": satis, "brut": brut, "net": net, "net_toplam": net, "vergi_oncesi": vo, "cfo": cfo,
                 "amortisman": amortisman} | ek
    return {k: v * 1e6 if v is not None else None for k, v in d.items()}


def bakiye(ozk=2000.0, nakit=100.0, fy=0.0, kv=0.0, uv=0.0, toplam=None):
    d = {"varlik": 5000.0, "ozkaynak": ozk, "ozkaynak_toplam": toplam or ozk, "nakit": nakit, "fin_yatirim": fy,
         "borc_kv": kv, "borc_uv_kv": 0.0, "borc_uv": uv}
    return {k: v * 1e6 for k, v in d.items()}


def rapor(kum, kum0, c=None, c0=None, bil=None, bil0=None, bicim="genel", ay=9, bitis="2026-09-30", nitelik="Konsolide"):
    return {"bicim": bicim, "nitelik": nitelik, "baslangic": bitis[:4] + "-01-01", "bitis": bitis, "ay": ay, "kum": kum,
            "kum0": kum0, "ceyrek": c, "ceyrek0": c0, "bil": bil or bakiye(), "bil0": bil0 or bakiye(1800),
            "bil0_tarih": f"{int(bitis[:4]) - 1}-12-31"}


def yil(ozk=1800.0, **a):
    d = akim(**({"satis": 1500, "brut": 450, "net": 120, "vo": 150, "cfo": 130, "amortisman": 60} | a))
    return rapor(d, d, bil=bakiye(ozk), ay=12, bitis="2025-12-31")


def analiz(son, y=None, sektor="Sanayi", tufe=lambda h, k: 1.30, dokuz=None, kod="XXXXX", bugun=BUGUN):
    return ba.analiz(kod, {"no": "1", "tarih": datetime(2026, 11, 9), "son": son, "yil": y, "dokuz": dokuz}, sektor, tufe, bugun)


def metin(a, baslik):
    return next(m["metin"] for m in a["maddeler"] if m["baslik"].startswith(baslik))


def durum(a, baslik):
    return next(m["durum"] for m in a["maddeler"] if m["baslik"].startswith(baslik))


def konular(a, yon):
    return [g["konu"] for g in a[yon]]


IYI = dict(kum=akim(3000, 900, 400, 500, 450, 90, genel_yonetim=-300), kum0=akim(2500, 700, 300, 380, 200, 80, genel_yonetim=-280))


# ---- yazım
def test_tutar_ve_oran_yazimi():
    assert ba.tl(1.2345e9) == "1,2 milyar TL" and ba.tl(395.96e9) == "396 milyar TL" and ba.tl(-55e6) == "−55 milyon TL"
    assert ba.degisim_metni(0.02) == "neredeyse aynı" and ba.degisim_metni(-0.25) == "%25 düştü"
    assert ba.degisim_metni(2.4) == "3,4 katına çıktı" and ba.degisim(5, 0) is None and ba.degisim(5, -3) is None


@pytest.mark.parametrize("simdi, once, yon, parca", [
    (120, 100, "artti", "%20 arttı"), (80, 100, "dustu", "%20 düştü"), (101, 100, "ayni", "neredeyse aynı"),
    (50, -20, "kara_gecti", "geçen yıl 20 milyon TL zarar vardı"), (-10, 40, "zarara_dondu", "geçen yıl 40 milyon TL kâr vardı"),
    (-10, -40, "zarar_kuculdu", "Net zarar 10 milyon TL"), (-90, -40, "zarar_buyudu", "Net zarar 90 milyon TL")])
def test_kar_metni_yonleri(simdi, once, yon, parca):
    m, y = ba.kar_metni("net kâr", simdi * 1e6, once * 1e6, ba.degisim(simdi, once))
    assert y == yon and parca in m


# ---- enflasyon muhasebesi
def test_enflasyon_muhasebesi_raporlardan_anlasilir():
    son = rapor(**IYI, c=akim(1000, 300, 120, genel_yonetim=-100), c0=akim(800, 200, 90, genel_yonetim=-90))
    son["bil0"] = bakiye(1800 * 1.24)
    a = analiz(son, yil(1800))
    assert "enflasyondan arındırılmış" in metin(a, "Kâr ve satış") and "enflasyon düşülünce" not in metin(a, "Kâr ve satış")
    son["bil0"] = bakiye(1800)
    a = analiz(son, yil(1800))
    assert "arındırılmamış; yıllık enflasyon %30" in metin(a, "Kâr ve satış")


def test_yil_raporu_yoksa_liste_kullanilir(tmp_path):
    son = rapor(**IYI)
    assert ba.endeksleme({"son": son, "yil": None}, "THYAO") == (False, None)
    assert ba.endeksleme({"son": son, "yil": None}, "LINK") == (True, None)
    assert ba.endeksleme({"son": son | {"bicim": "banka"}, "yil": None}, "LINK") == (False, 1.0)
    assert not ba.listede_mi("THYAO", tmp_path / "yok.yaml")


def test_enflasyonun_altindaki_artis_iyi_sayilmaz():
    son = rapor(**IYI, c=akim(1150, 330, 115, genel_yonetim=-100), c0=akim(1000, 300, 100, genel_yonetim=-100))
    a = analiz(son, yil(1800))          # özkaynak aynı: enflasyon muhasebesi yok, TÜFE %30
    assert "ana iş kârı artışı enflasyonun altında" in [g["kisa"] for g in a["eksi"]]
    assert "Satış 1,1 milyar TL, %15 arttı (enflasyon düşülünce %12 düştü)" in metin(a, "Kâr ve satış")
    assert durum(a, "Kâr ve satış") == "zayif"
    # TÜFE yoksa yorum enflasyondan arındırılmadığını söyler, enflasyon rakamı uydurmaz
    a = analiz(son, yil(1800), tufe=lambda h, k: None)
    assert "enflasyondan arındırılmamış" in metin(a, "Kâr ve satış") and "yıllık enflasyon" not in metin(a, "Kâr ve satış")


# ---- kâr kalitesi
def _kalite(**kum):
    d = {"satis": 1000, "brut": 300, "genel_yonetim": -200, "net": 80, "vo": 100, "cfo": 90, "amortisman": 20} | kum
    return analiz(rapor(akim(**d), akim(900, 250, 60, 80, 50, 18, genel_yonetim=-180)), yil(1800))


def test_ana_isten_gelen_ve_nakde_donen_kar_iyidir():
    a = _kalite()
    assert durum(a, "Kâr gerçek mi") == "iyi" and "nakit" in konular(a, "arti")
    assert "İşletmeden 90 milyon TL nakit girdi; 80 milyon TL net kârı destekliyor" in metin(a, "Kâr gerçek mi")


def test_tek_seferlik_yatirim_geliri_payi_soylenir():
    a = _kalite(genel_yonetim=-280, yat_gelir=60)
    assert "Bu kârın %60 kadarı yatırım gelirlerinden" in metin(a, "Kâr gerçek mi")
    assert next(g["kisa"] for g in a["eksi"] if g["konu"] == "yatirim") == "9 aylık kârının çoğu yatırım gelirlerinden"
    assert "yatırım gelirlerinden" not in metin(_kalite(yat_gelir=29), "Kâr gerçek mi")     # %30 eşiğinin altı söylenmez


def test_parasal_kazanc_finansman_giderinden_buyukse_eksidir():
    a = _kalite(genel_yonetim=-280, parasal=100, fin_gider=-20)
    assert "parasal kazanç" in metin(a, "Kâr gerçek mi") and "20 milyon TL finansman gideri düşülünce" in metin(a, "Kâr gerçek mi")
    assert "parasal" in konular(a, "eksi")
    b = _kalite(genel_yonetim=-200, parasal=100, fin_gider=-120)   # borcun gideri kazançtan büyük: kazanç kârı şişirmiyor
    assert "finansman gideri bundan büyük" in metin(b, "Kâr gerçek mi") and "parasal" not in konular(b, "eksi")


def test_nakde_donmeyen_kar():
    a = _kalite(cfo=40)
    assert "80 milyon TL net kârın ancak %50 kadarı" in metin(a, "Kâr gerçek mi") and "nakit" in konular(a, "eksi")
    a = _kalite(cfo=-30)
    assert "işletmeden 30 milyon TL nakit çıktı" in metin(a, "Kâr gerçek mi")
    assert "nakit akışı okunamadı" in metin(_kalite(cfo=None), "Kâr gerçek mi")


def test_zararda_neden_soylenir():
    a = _kalite(net=-50, vo=-50, fin_gider=-140, cfo=30)
    m = metin(a, "Kâr gerçek mi")
    assert "vergi öncesi zarar 50 milyon TL, ana iş kârı 100 milyon TL" in m
    assert "en çok finansman gideri eritti (140 milyon TL)" in m and "Net zarara rağmen işletmeden 30 milyon TL nakit girdi" in m
    a = _kalite(net=-50, vo=-50, genel_yonetim=-350, cfo=-10)
    assert durum(a, "Kâr gerçek mi") == "zayif" and "işletmesi nakit tüketiyor" in [g["kisa"] for g in a["eksi"]]


def test_satir_eksikse_cumle_uydurulmaz():
    a = _kalite(brut=None)
    assert durum(a, "Kâr gerçek mi") == "bilinmiyor" and "ayrıştırılamadı" in metin(a, "Kâr gerçek mi")


# ---- borç
def _borc(b, b0, sektor="Sanayi", **kum):
    d = {"satis": 1000, "brut": 300, "genel_yonetim": -200, "net": 80, "vo": 100, "cfo": 90, "amortisman": 20} | kum
    y = rapor(akim(1200, 300, 90, 100, 90, 40, genel_yonetim=-200), akim(), bil=bakiye(1800), ay=12, bitis="2025-12-31")
    return analiz(rapor(akim(**d), akim(900, 250, 60, 80, 50, 20, genel_yonetim=-180), bil=b, bil0=b0), y, sektor)


def test_borc_favok_son_12_ay_ve_yon():
    # Son 12 ay FAVÖK = (100+20) + (100+40) − (70+20) = 170; yıl sonu FAVÖK 140
    a = _borc(bakiye(2000, 100, uv=780), bakiye(1800, 100, uv=240))
    assert a["olculer"]["borc_favok"] == pytest.approx(4.0) and a["olculer"]["borc_favok0"] == pytest.approx(1.0)
    m = metin(a, "Borç")
    assert "Net borç 680 milyon TL" in m and "FAVÖK'ünün 4,0 katı, yıl sonunda 1,0 kattı: borç yükü artıyor" in m
    assert durum(a, "Borç") == "zayif" and "borç yükü yüksek ve artıyor" in [g["kisa"] for g in a["eksi"]]
    assert durum(_borc(bakiye(2000, 100, uv=270), bakiye(1800, 100, uv=270)), "Borç") == "iyi"
    a = _borc(bakiye(2000, 100, uv=440), bakiye(1800, 100, uv=520))     # 2,0 kat; 3,0'dan iniyor
    assert durum(a, "Borç") == "orta" and "borç yükü azalıyor" in [g["kisa"] for g in a["arti"]]


def test_net_nakit():
    a = _borc(bakiye(2000, 500, uv=100), bakiye(1800, 100, uv=300))
    assert "finansal borçtan 400 milyon TL fazla" in metin(a, "Borç") and "net borç 200 milyon TL idi" in metin(a, "Borç")
    assert "nakdi borcundan fazla" in [g["kisa"] for g in a["arti"]]


def test_favok_eksi_ve_hesaplanamayan():
    a = _borc(bakiye(2000, 100, uv=400), bakiye(1800, 100, uv=400), genel_yonetim=-700)
    assert "FAVÖK eksi" in metin(a, "Borç") and durum(a, "Borç") == "zayif" and "borc_favok" not in a["olculer"]
    a = _borc(bakiye(2000, 100, uv=400), bakiye(1800, 100, uv=400), amortisman=None)
    assert "hesaplanamadı" in metin(a, "Borç") and durum(a, "Borç") == "bilinmiyor"


@pytest.mark.parametrize("sektor", ["Holding", "GYO"])
def test_holding_ve_gyoda_favok_uygun_degil(sektor):
    a = _borc(bakiye(2000, 100, uv=500), bakiye(1800, 100, uv=400), sektor)
    assert "bu şirkette uygun ölçü değil" in metin(a, "Borç") and "özkaynağın %20 kadarı" in metin(a, "Borç")
    assert "borc_favok" not in a["olculer"] and durum(a, "Borç") == "iyi"


def test_finans_kolu_olan_sanayi_sirketinde_favok_kullanilmaz():
    a = _borc(bakiye(2000, 100, uv=3000), bakiye(1800, 100, uv=400), finans_brut=90)
    assert "finans kolu bilançoya karışıyor" in metin(a, "Borç") and durum(a, "Borç") == "orta" and "borc" not in konular(a, "eksi")


# ---- banka, sigorta, finansman, aracı kurum
def _finans(bicim, kum, kum0=None, ozk=1000.0, sektor="Banka"):
    ortak = {"net": 300.0, "net_toplam": 300.0, "vergi_oncesi": 400.0}
    f = lambda d: {k: v * 1e6 for k, v in (ortak | d).items()}
    return analiz(rapor(f(kum), f(kum0 or kum), f(kum), f(kum0 or kum), bakiye(ozk), bakiye(ozk), bicim), sektor=sektor)


def test_banka_kurallari():
    a = _finans("banka", {"net_faiz": 700, "komisyon": 200, "faaliyet_geliri": 1000, "karsilik": -250})
    m = metin(a, "Kâr gerçek mi")
    assert "faaliyet gelirinin %90 kadarı faiz ve komisyondan" in m and "karşılığı gelirin %25 kadarını" in m
    assert "FAVÖK bankada uygun ölçü değil" in m and "bankada" in metin(a, "Borç").lower()
    assert a["olculer"]["roe"] == pytest.approx(0.4) and "yıllık %40 ediyor" in metin(a, "Özkaynak kârlılığı")
    assert "özkaynak kârlılığı enflasyonun üstünde" in [g["kisa"] for g in a["arti"]]
    a = _finans("banka", {"net_faiz": 300, "komisyon": 100, "faaliyet_geliri": 1000, "karsilik": 0, "net": 100})
    assert "gelirinin çoğu faiz ve komisyon dışından" in [g["kisa"] for g in a["eksi"]]
    assert "özkaynak kârlılığı enflasyonun altında" in [g["kisa"] for g in a["eksi"]]


def test_sigorta_kurallari():
    a = _finans("sigorta", {"teknik": 100, "yatirim_aktarilan": 180}, sektor="Sigorta")
    assert "sigortacılık zararı 80 milyon TL" in metin(a, "Kâr gerçek mi") and durum(a, "Kâr gerçek mi") == "orta"
    assert "uygun ölçü değil" in metin(a, "Borç")
    a = _finans("sigorta", {"teknik": 300, "yatirim_aktarilan": 180}, sektor="Sigorta")
    assert "sigortacılıktan da kazanıyor" in [g["kisa"] for g in a["arti"]]


def test_finansman_kurallari():
    a = _finans("finansman", {"esas_gelir": 900, "esas_kar": 200, "spk_kar": 240}, sektor="Finansman")
    assert "%60 kadarı menkul kıymet işlemlerinden" in metin(a, "Kâr gerçek mi") and "kalite" in konular(a, "eksi")
    assert "uygun ölçü değil" in metin(a, "Borç")


def test_araci_kurumda_satis_yorumlanmaz():
    a = _borc(bakiye(), bakiye(), "Aracı kurum")
    assert "satış tutarı alım satım hacmidir" in metin(a, "Kâr ve satış") and "uygun değil" in metin(a, "Kâr gerçek mi ve borç")
    assert "borc_favok" not in a["olculer"]


# ---- dönem, eski ve eksik veri
def test_suresi_gecen_bilanco_yorumlanmaz():
    son = rapor(**IYI, bitis="2026-06-30", ay=6)
    a = analiz(son, bugun=date(2026, 12, 22))
    assert a["durum"] == "eski" and not a["maddeler"] and not a["arti"] and "2026 3. çeyrek bilançosu KAP'ta görünmüyor" in a["sonuc"]
    assert analiz(son, bugun=date(2026, 11, 10))["durum"] == "tamam"
    yeni = rapor(**IYI)                                   # 9 aylık rapor, yıl sonu raporunun süresi (Mart) dolana dek geçerli
    assert analiz(yeni, bugun=date(2027, 3, 11))["durum"] == "tamam" and analiz(yeni, bugun=date(2027, 4, 1))["durum"] == "eski"


def test_rapor_okunamazsa_cumle_yok():
    for k in (None, {"no": "1", "tarih": None, "son": None}):
        a = ba.analiz("X", k, None, None, BUGUN)
        assert a["durum"] == "yok" and not a["maddeler"] and not a["eksi"]


def test_dorduncu_ceyrek_yil_sonundan_dokuz_ay_dusulerek():
    dokuz = rapor(akim(700, 200, 60), akim(600, 150, 50))
    son = rapor(akim(1000, 300, 100, 120, 100, 30), akim(900, 250, 80, 90, 70, 20), ay=12, bitis="2026-12-31")
    son["bil0"] = bakiye(1800)
    a = analiz(son, yil(1800), dokuz=dokuz, bugun=date(2027, 2, 20))
    assert a["donem"] == "2026 4. çeyrek" and a["olculer"]["net"] == pytest.approx(40e6) and a["olculer"]["net0"] == pytest.approx(30e6)
    assert any("yaklaşıktır" in n for n in a["notlar"])
    a = analiz(son, yil(1800), bugun=date(2027, 2, 20))      # 9 aylık yoksa yılın tamamı kıyaslanır
    assert a["olculer"]["net"] == pytest.approx(100e6)
    assert next(m["baslik"] for m in a["maddeler"]) == "Kâr ve satış · 2026 yılında"


def test_konsolide_olmayan_rapor_belirtilir():
    assert any("konsolide olmayan" in n for n in analiz(rapor(**IYI, nitelik="Konsolide Olmayan"), yil())["notlar"])


# ---- tek cümle sonuç
def _g(konu, kisa):
    return {"konu": konu, "kisa": kisa, "uzun": kisa}


def test_sonuc_cumlesi():
    s = {"arti": [_g("kar", "net kâr artıyor"), _g("ana_is", "ana iş kârı artıyor"), _g("borc", "borç yükü düşük")],
         "eksi": [_g("nakit", "9 aylık kârının bir kısmı nakde dönmedi"), _g("yatirim", "9 aylık kârının çoğu yatırım gelirlerinden")]}
    assert ba._sonuc(s) == ("Ana iş kârı artıyor ve borç yükü düşük; ama 9 aylık kârının çoğu yatırım gelirlerinden.")
    assert ba._sonuc({"arti": [], "eksi": []}) == "Belirgin bir değişiklik yok."
    assert ba._sonuc({"arti": [], "eksi": [_g("borc", "borç yükü yüksek")]}) == "Borç yükü yüksek."


def test_metinlerde_vaat_ve_emir_yok():
    kaynak = (Path(ba.__file__).read_text(encoding="utf-8") + Path(ba.__file__).with_name("hisse_dosyasi.py").read_text(encoding="utf-8")).lower()
    for yasak in ("kazandırır", "kesin yüksel", "alınmalı", "satılmalı", "hedef fiyat", "garanti"):
        assert yasak not in kaynak
    assert "sinyali değildir" in ba.NOT and "tavsiyesi değildir" in ba.NOT and "beklenti verisi yok" in ba.BEKLENTI_YOK
