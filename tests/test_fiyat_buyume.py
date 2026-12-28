"""src/fiyat_buyume.py: fiyatın istediği büyüme, 2022'den beri gerçekleşen, hangi hissede sayı verilmez, cümleler."""
import pandas as pd
import pytest

from src import fiyat_buyume as fb

ENDEKS = {(y, c): 1.5 ** (y - 2022 + (c - 4) / 4) for y in range(2021, 2028) for c in range(1, 5)}
TUFE = lambda a, b: ENDEKS[a] / ENDEKS[b]


def ozet(bitis, ay, net, net0, satis=1000.0, satis0=1000.0, oz=500.0, oz0=500.0):
    y = int(bitis[:4])
    d = lambda n, s: {"net": n, "satis": s}
    return {"bicim": "genel", "nitelik": "Konsolide", "baslangic": f"{y}-01-01", "bitis": bitis, "ay": ay, "kum": d(net, satis), "kum0": d(net0, satis0),
            "bil": {"ozkaynak": oz, "ozkaynak_toplam": oz}, "bil0": {"ozkaynak": oz0, "ozkaynak_toplam": oz0}, "bil0_tarih": f"{y - 1}-12-31"}


def satir(**ek):
    return pd.Series({"oran_kaynak": "hesap", "veri_durumu": "tutuyor", "fk": 20.0, "net_soy": 100.0, "tek_seferlik_pay": 0.0} | ek, name="ABC")


def ger(kar, kar2=None, **ek):
    return {"net": 100.0, "neden": "", "kar": kar, "kar2": kar if kar2 is None else kar2, "satis": 0.02, "net22": 90e9, "net23": 95e9} | ek


def test_gereken_buyume_fiyati_geri_verir():
    for fk in (3, 8, 12.75, 20, 45):
        for k in (fb.K_ALT, fb.K_UST):
            assert fb.carpan(fb.gereken(fk, k), k) == pytest.approx(fk, rel=1e-6)
    assert fb.gereken(20, .10) == pytest.approx(.082, abs=.001) and fb.gereken(8, .10) == pytest.approx(-.047, abs=.001)
    assert fb.gereken(20, .15) == pytest.approx(.167, abs=.001)
    assert fb.gereken(12.75, .10) == pytest.approx(.02, abs=1e-4)          # her yıl %2: sonsuz büyüme formülüyle aynı
    assert fb.gereken(0, .10) is None and fb.gereken(-3, .10) is None and fb.gereken(None, .10) is None
    assert fb.gereken(20, .10, r=.20) > fb.gereken(20, .10) and fb.gereken(30, .15, r=.20) is None      # yeniden yatırım gerekeni artırır


def _gecmis(tms):
    c = TUFE((2024, 4), (2023, 4)) if tms else 1.0
    return fb.gecmis_kur(ozet("2023-12-31", 12, 90.0, 80.0, 900, 800), ozet("2024-12-31", 12, 70.0, 90.0 * c, 900, 900 * c), tms, TUFE)


@pytest.mark.parametrize("tms", [True, False])
def test_gerceklesen_enflasyon_dusulmus(tms):
    """Reel kârı hep aynı kalan şirkette büyüme sıfırdır: iki muhasebede de."""
    g = _gecmis(tms)
    assert g["durum"] == "" and (g["net22"], g["net23"], g["satis22"]) == (80.0, 90.0, 800)
    h, y25 = (2026, 3), (2025, 4)
    if tms:      # her tutar kendi raporunun dönem sonu TL'sinde
        c22, c25 = TUFE(h, (2023, 4)), TUFE(h, y25)
        reel = 80.0 * c22                                            # bugünkü TL
        son = ozet("2026-09-30", 9, reel * .75, reel * .75, oz=600, oz0=500 * c25)
        k = {"son": son, "yil": ozet("2025-12-31", 12, reel / c25, reel / c25)}
    else:
        reel = 80.0 * TUFE((2026, 1), (2022, 2))
        k = {"son": ozet("2026-09-30", 9, reel * .75, 10.0), "yil": ozet("2025-12-31", 12, 10.0 + reel * .25, 1.0)}
    x = fb.gerceklesen("ABC", k, TUFE, {"ABC": g})
    assert x["net"] == pytest.approx(reel) and x["kar"] == pytest.approx(0, abs=1e-6) and x["net22"] == pytest.approx(reel)
    assert x["kar2"] is not None and (x["kar2"] < 0) == (x["net23"] > x["net22"])


def test_gerceklesen_yazilmayan_durumlar():
    g = _gecmis(True)
    k = {"son": ozet("2026-09-30", 9, 50, 50, oz0=500 * TUFE((2026, 3), (2025, 4))), "yil": ozet("2025-12-31", 12, 50, 50)}
    al = lambda gec, dosya=k: fb.gerceklesen("ABC", dosya, TUFE, gec)
    assert al({})["neden"] == "2022 raporu yok"
    assert "tutmuyor" in al({"ABC": g | {"durum": "tutmuyor"}})["neden"]
    x = al({"ABC": g | {"net22": -5.0}})
    assert x["kar"] is None and "zarardaydı" in x["neden"] and x["satis"] is not None
    assert al({"ABC": g}, {"son": None})["kar"] is None and al({"ABC": g}, None)["kar"] is None
    assert al({"ABC": g}, {"son": k["son"], "yil": None})["kar"] is None                # son 12 ay kurulamaz


def test_2023_iki_raporda_tutmuyorsa_isaretlenir():
    c = TUFE((2024, 4), (2023, 4))
    a = ozet("2023-12-31", 12, 90.0, 80.0, 900, 800)
    assert fb.gecmis_kur(a, ozet("2024-12-31", 12, 70, 120 * c, 900, 900 * c), True, TUFE)["durum"] == "tutmuyor"
    x = fb.gecmis_kur(a, ozet("2024-12-31", 12, 70, 90 * c, 900, 1200 * c), True, TUFE)
    assert x["durum"] == "" and x["satis22"] is None                                    # satış tanımı değişmiş: satış yazılmaz
    assert fb.gecmis_kur(a, None, True, TUFE) is None and fb.gecmis_kur(None, a, True, TUFE) is None


@pytest.mark.parametrize("ek, sektor, parca", [
    ({}, "Banka", "finans"), ({}, "Aracı kurum", "finans"), ({}, "GYO", "değer artışı"), ({}, "Holding", "holding"),
    ({"net_soy": -5.0, "fk": -4.0}, "Gıda, içecek", "zararda"), ({"fk": 111.0}, "Bilişim", "sıfıra yakın"),
    ({"tek_seferlik_pay": 1.3}, "Gıda, içecek", "kâr kalmıyor"), ({"veri_durumu": "tutmuyor"}, "Gıda, içecek", "doğrulanamadı"),
    ({"oran_kaynak": "isy"}, "Gıda, içecek", "doğrulanamadı"), ({"net_soy": None}, "Gıda, içecek", "kurulamadı")])
def test_sayi_verilmeyen_hisseler(ek, sektor, parca):
    s = fb.hesapla(satir(**ek), 100.0, sektor, ger(.05))
    assert parca in s["neden"] and "alt" not in s
    assert "doğrulanamadı" in fb.hesapla(None, 100.0, None, None)["neden"]


def test_fiyat_degisince_gereken_buyume_de_degisir():
    r = satir(kapanis_isy=100.0, piyasa_degeri_mn_tl=2.0, oran_pd_tl=2e6)
    a, b = (fb.hesapla(r, f, "Gıda, içecek", ger(.05)) for f in (100.0, 120.0))
    assert a["alt"] == pytest.approx(fb.gereken(20, .10)) and b["alt"] == pytest.approx(fb.gereken(24, .10))


@pytest.mark.parametrize("fk, g, g2, sinif, parca", [
    (20, .02, .03, fb.HIZLI, "hızlı büyüme istiyor"), (20, -.05, -.02, fb.HIZLI, "fiyat ise büyüme istiyor"),
    (8, -.30, -.30, fb.HIZLI, "yavaşlamasını istiyor"), (20, .40, .30, fb.YAVAS, "yavaş büyümeyle yetiniyor"),
    (5, .10, .05, fb.YAVAS, "şirket ise geçmişte büyüdü"), (5, -.02, -.01, fb.YAVAS, "hızlı küçüleceğini varsayıyor"),
    (20, .12, .12, fb.YAKIN, "yakın"), (20, .40, .05, fb.DEGISKEN, "net değil"), (20, None, None, fb.YOK, "Geçmişle kıyas yok")])
def test_cumleler(fk, g, g2, sinif, parca):
    x = ger(g, g2) if g is not None else {"net": None, "neden": "2022 raporu yok", "kar": None, "satis": None}
    s = fb.hesapla(satir(fk=fk), 100.0, "Gıda, içecek", x)
    assert s["sinif"] == sinif
    y = fb.yazi(s)
    assert parca in y["yargi"] and y["renk"] != "artis"            # yeşil yok: alım sinyali sanılmasın
    assert y["satirlar"][0][0] == "Fiyatın istediği, en az" and len(y["satirlar"]) == (1 if g is None else 3)
    assert bool(y["ek"]) == (s["alt"] >= .005) and ("Yine de" in y["ek"]) == (sinif == fb.YAVAS and s["alt"] >= .005)


def test_yeni_bilanco_oranlara_islenmediyse_kiyas_yok():
    s = fb.hesapla(satir(), 100.0, "Gıda, içecek", ger(.4, net=150.0))
    assert s["sinif"] == fb.YOK and "henüz" in s["ger"]["neden"] and len(fb.yazi(s)["satirlar"]) == 1
    r = satir(); r.name = "KRDMD"
    assert fb.hesapla(r, 100.0, "Metal ana", ger(.4, net=150.0))["sinif"] == fb.YAVAS      # pay grubu: kaynak yalnız kendi payını yazar


def test_yan_gelir_uyarisi_ve_isaretler():
    y = fb.yazi(fb.hesapla(satir(tek_seferlik_pay=.57), 100.0, "Ulaştırma", ger(-.12)))
    assert any("%57" in n for n in y["notlar"]) and y["satirlar"][1][1] == "−\u2060%12"
    assert [fb.yuzde(v) for v in (.004, -.004, .08)] == ["%0", "%0", "+\u2060%8"]


def test_sabit_dosya():
    d = fb.gecmis_oku()
    assert len(d) > 450 and d["THYAO"]["durum"] == "" and d["THYAO"]["net22"] > 4e10
    assert all(set(v) == {"bitis", "net22", "net23", "satis22", "durum"} and v["bitis"][:4] in ("2023", "2024") for v in d.values())
