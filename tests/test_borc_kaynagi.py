"""Borcun kaynağı ve yatırımın durumu (src/borc_kaynagi.py): köprü toplamı, cümleler, uygun olmayan şirketler."""
from datetime import date

import pytest

from src import bilanco_analisti as ba, borc_kaynagi as bk, hisse_ekrani as he, kap_bilanco as kb

BUGUN = date(2026, 12, 28)
MN = 1e6


def bakiye(kv=0.0, uv=0.0, nakit=0.0, fin=0.0, oz=1000.0):
    return {"borc_kv": kv * MN, "borc_uv_kv": 0.0, "borc_uv": uv * MN, "nakit": nakit * MN, "fin_yatirim": fin * MN,
            "ozkaynak": oz * MN, "ozkaynak_toplam": oz * MN, "azinlik": 0.0}


def akis(**d):
    return {k: None for k in kb.NAKIT} | {k: v * MN for k, v in ({"cfo": 0, "cfi": 0, "cff": 0, "sermaye_ihtiyaci": 0} | d).items()}


def gelir(satis=1000.0, brut=300.0, gider=-100.0, amortisman=50.0):
    return {"satis": satis * MN, "brut": brut * MN, "finans_brut": 0.0, "pazarlama": gider * MN, "genel_yonetim": 0.0, "arge": 0.0,
            "amortisman": amortisman * MN, "fin_gider": 0.0, "net": 10 * MN}


def rapor(bitis, ay, bil, bil0, n, n0=None, g=None, g0=None, ek=None):
    y = int(bitis[:4])
    return {"bicim": kb.GENEL, "nitelik": "Konsolide", "baslangic": f"{y}-01-01", "bitis": bitis, "ay": ay, "bil": bil, "bil0": bil0,
            "bil0_tarih": f"{y - 1}-12-31", "kum": g or gelir(), "kum0": g0 or gelir(), "ceyrek": None, "ceyrek0": None,
            "nakit_akis": {"kum": n, "kum0": n0 or akis()}, "ek": {"bil": ek or {}, "bil0": {}}}


def dosya(son, yil=None):
    return {"son": son, "yil": yil, "dokuz": None, "no": "1", "tarih": None}


# NETAS'ın 30.09.2026 ve 31.12.2025 raporları (KAP 1695692), milyon TL
NETAS = dosya(
    rapor("2026-09-30", 9, bakiye(3137.3, 548.8, 369.7, 116.8, -148.4), bakiye(2099.5, 862.3, 357.0, 0, -301.3),
          akis(cfo=39.3, sermaye_ihtiyaci=-489.1, alacak=-1236.6, sozlesme=-1208.3, stok=-99.1, satici=1947.6, cfi=-114.6, yatirim=-14.1,
               yatirim_satis=0.6, faiz_gelir_i=23.9, cff=-68.7, faiz_f=-225.1),
          ek={"alacak": 6226.5 * MN, "sozlesme": 2378 * MN, "satici": 7797.7 * MN, "satici_grup": 5053.2 * MN, "duran": 170.9 * MN,
              "kullanim": 447.5 * MN}),
    rapor("2025-12-31", 12, bakiye(2099.5, 862.3, 357.0, 0, -301.3), bakiye(1300, 827.6, 341.6, 0, 40),
          akis(cfo=-84.0, sermaye_ihtiyaci=-222.2, alacak=-195.0, sozlesme=-88.5, stok=-48.8, satici=611.7, cfi=-19.4, yatirim=-12.2,
               yatirim_satis=3.0, cff=-368.4, faiz_f=-224.6, faiz_gelir_f=33.9)))


def test_kopru_toplami_net_borc_degisimine_esit():
    d, neden = bk.donemler(NETAS, 1.0)
    assert neden == "" and [x["ad"] for x in d] == ["2025", "2026 ilk 9 ay"]
    for x in d:
        s = x["satir"]
        assert sum(s[a] for a in ("is", "sermaye", "yatirim", "faiz", "ortak", "diger_yatirim", "artik")) == pytest.approx(x["bas"] - x["son"])
        assert s["alacak_stok"] + s["tedarik"] == pytest.approx(s["sermaye"])
    assert d[0]["son"] == pytest.approx(d[1]["bas"])
    assert d[1]["satir"]["alacak_stok"] == pytest.approx(-2544.0 * MN)


def test_netas_kaynagi_yatirim_degil_alacak_ve_kasadan_gecmeyen():
    b = bk.hesapla("NETAS", NETAS, "Teknoloji", bugun=BUGUN)
    assert b["durum"] == "tamam" and b["yon"].startswith("Net borç 3,2 milyar TL; 2024 sonunda 1,8 milyar TL idi")
    assert "kasadan geçmeyen etkiler" in b["sonuc"] and bk.SATIS in b["sonuc"] and "yatırım" not in b["sonuc"]
    assert "tahsil edilmeyen satışlar (tedarikçi ve avanslardan gelen para düşülünce 711 milyon TL)" in b["sonuc"]      # tablodaki brüt 2,5 mr ile karışmasın
    metin = {x["ad"]: x for x in b["borc"]}
    assert metin["Bir yıl içinde ödenecek"]["iyi"] is False and "%85" in metin["Bir yıl içinde ödenecek"]["metin"]
    assert "8,6 mr" in metin["Tahsil edilmeyen satış"]["metin"] and "%65 kadarı grup şirketlerine" in metin["Tedarikçiye borç"]["metin"]
    assert "kiralamayla gelen varlıklar hariç" in b["yatirim"][0]["metin"]     # kullanım hakkı büyük: amortisman kıyası yok
    assert "kendi döneminin parasıyla" in " ".join(b["notlar"])


def test_enflasyon_muhasebesinde_onceki_yil_bugunku_paraya_cevrilir():
    y = rapor("2025-12-31", 12, bakiye(100, 0, 0), bakiye(50, 0, 0), akis(cfo=20, yatirim=-60, cfi=-60))
    s = rapor("2026-09-30", 9, bakiye(100, 0, 0), bakiye(120, 0, 0, oz=1200), akis(cfo=10))
    k = dosya(s, y)
    assert ba.endeksleme(k) == (True, pytest.approx(1.2))
    d, _ = bk.donemler(k, 1.2)
    assert d[0]["bas"] == pytest.approx(60 * MN) and d[0]["satir"]["yatirim"] == pytest.approx(-72 * MN)
    carpan = {((2026, 3), (2025, 4)): 1.2, ((2025, 4), (2024, 4)): 1.3}
    b = bk.hesapla("X", k, None, lambda a, c: carpan.get((a, c)), BUGUN)
    assert "çevrildi" in " ".join(b["notlar"])


def test_dusus_enflasyondansa_odeme_gibi_yazilmaz():
    s = rapor("2026-09-30", 9, bakiye(100, 0, 0), bakiye(120, 0, 0, oz=1200), akis(cfo=1))
    k = dosya(s, rapor("2025-12-31", 12, bakiye(100, 0, 0), bakiye(100, 0, 0), akis(cfo=1)))
    tufe = lambda a, c: 1.2
    assert "enflasyon eritti" in bk.hesapla("X", k, None, tufe, BUGUN)["sonuc"]
    # TÜFE yoksa ya da erime enflasyonun açıklayacağından büyükse neden iddia edilmez
    assert "kasadan geçmeyen etkiler" in bk.hesapla("X", k, None, None, BUGUN)["sonuc"]


def test_menkul_kiymet_alimi_borcu_degistirmez():
    s = rapor("2026-09-30", 9, bakiye(100, 0, 10, 50), bakiye(100, 0, 60, 0), akis(cfi=-50))
    r = bk.donemler(dosya(s), None)[0][0]["satir"]
    assert r["diger_yatirim"] == 0 and r["artik"] == pytest.approx(0)
    s["nakit_akis"]["kum"]["cfi"] = 10 * MN         # satış geliri, düşen menkul kıymetten küçük: işaret ters dönmez
    s["bil"]["fin_yatirim"], s["bil0"]["fin_yatirim"] = 0.0, 50 * MN
    assert bk.donemler(dosya(s), None)[0][0]["satir"]["diger_yatirim"] == 0


def test_ters_isaretli_ya_da_eksik_raporda_kaynak_yazilmaz():
    for bozuk in (akis(cfo=10, yatirim=60, cfi=60), akis(cfo=10) | {"sermaye_ihtiyaci": None}):
        b = bk.hesapla("X", dosya(rapor("2026-09-30", 9, bakiye(100), bakiye(50), bozuk)), None, bugun=BUGUN)
        assert b["tablo"] is None and b["sonuc"] == "" and "kaynağı ayrılamadı" in b["yon"]
        assert "okunamadı" in b["yatirim"][0]["metin"]


def test_net_nakitte_borcu_buyuten_aranmaz():
    b = bk.hesapla("X", dosya(rapor("2026-09-30", 9, bakiye(10, 0, 100), bakiye(10, 0, 200), akis(cfo=-100))), None, bugun=BUGUN)
    assert b["yon"].startswith("Net borcu yok") and b["sonuc"] == "" and b["tablo"] is None
    b = bk.hesapla("X", dosya(rapor("2026-09-30", 9, bakiye(0, 0, 100), bakiye(0, 0, 200), akis(cfo=-100))), None, bugun=BUGUN)
    assert b["yon"] == "Finansal borcu yok." and b["borc"] == []


@pytest.mark.parametrize("sektor, degisim, durum", [
    ("Banka", {"bicim": kb.BANKA}, "gizli"), ("Aracı kurum", {}, "gizli"), ("Holding", {"finans": 1}, "uygun_degil"), ("Holding", {}, "tamam")])
def test_uygun_olmayan_sirketler(sektor, degisim, durum):
    s = rapor("2026-09-30", 9, bakiye(100), bakiye(50), akis(cfo=-50))
    if degisim.get("finans"):
        s["kum"]["finans_brut"] = 200 * MN
    s |= {k: v for k, v in degisim.items() if k == "bicim"}
    assert bk.hesapla("X", dosya(s), sektor, bugun=BUGUN)["durum"] == durum


def test_eski_ve_okunmamis_rapor():
    s = rapor("2026-03-31", 3, bakiye(100), bakiye(50), akis())
    assert bk.hesapla("X", dosya(s), None, bugun=BUGUN)["durum"] == "eski"
    s = rapor("2026-09-30", 9, bakiye(100), bakiye(50), akis())
    del s["nakit_akis"]         # bu sürümden önce saklanmış kayıt
    assert not kb.tam_mi(dosya(s)) and bk.hesapla("X", dosya(s), None, bugun=BUGUN)["durum"] == "yok"
    assert bk.hesapla("X", None)["durum"] == "yok"


def test_yatirim_ve_favok():
    n = akis(cfo=100, yatirim=-150, cfi=-150)
    y = rapor("2025-12-31", 12, bakiye(100), bakiye(100), n, g=gelir(brut=400), g0=gelir(brut=300))
    s = rapor("2026-09-30", 9, bakiye(100), bakiye(100), n, n0=akis(yatirim=-50), g=gelir(brut=500), g0=gelir(brut=300),
              ek={"duran": 1000 * MN, "kullanim": 10 * MN})
    b = {x["ad"]: x for x in bk.hesapla("X", dosya(s, y), None, lambda a, c: 1.5, BUGUN)["yatirim"]}
    assert b["Son 12 ay yatırım"]["metin"] == "250 mn, amortismanın 5,0 katı: işini büyütecek düzeyde"      # 150 + 150 − 50
    assert b["Yıllık FAVÖK"]["metin"].startswith("2024 yılında 375 mn, şimdi 550 mn: +%47") and b["Yıllık FAVÖK"]["iyi"] is True
    assert "Yıllık FAVÖK" not in {x["ad"] for x in bk.hesapla("X", dosya(s, y), "GYO", lambda a, c: 1.5, BUGUN)["yatirim"]}


def test_borc_rakamlari_bilancoda_yinelenmez():
    a = {"tablo": [{"ad": "Satış"}, {"ad": "Net borç (yıl sonuna göre)"}], "satirlar": [{"ad": "Borç yükü", "metin": "FAVÖK'ün 3,7 katı", "durum": "zayif"},
                                                                                       {"ad": "9 ay kârı"}]}
    assert [x["ad"] for y in ("tablo", "satirlar") for x in he.borcsuz(a)[y]] == ["Satış", "9 ay kârı"]
    assert he.borc_yuku(a) == [{"ad": "Borç yükü", "metin": "FAVÖK'ün 3,7 katı", "iyi": False}] and he.borc_yuku(None) == []


def test_tablo_html_kacirilir_ve_isaretlenir():
    b = bk.hesapla("NETAS", NETAS, None, bugun=BUGUN)
    s = he.borc_tablosu(b["tablo"])
    assert len({len(x) for x in s}) == 1 and "dusus" in " ".join(s[1]) and s[-1][0] == "<b>Dönem sonu net borç</b>"
    assert "&#x27;" in he.metin_satirlari([{"ad": "Borç", "metin": "FAVÖK'ün", "iyi": None}])[0][1]
    assert "−\u2060%31" in he.metin_satirlari([{"ad": "Yıllık FAVÖK", "metin": "−%31", "iyi": False}])[0][1]


def test_on_iki_ay_yatirimi_bu_yilin_aylarindan_az_yazilmaz():
    """EKGYO: 2025 tam yıl harcaması 2025 ilk 9 aydan küçük (raporlar arası sınıflama farkı); 12 ay toplamı yanıltırdı."""
    import copy
    k = copy.deepcopy(NETAS)
    k["son"]["nakit_akis"]["kum"]["yatirim"], k["son"]["nakit_akis"]["kum0"]["yatirim"] = -3110.0 * MN, -1190.0 * MN
    k["yil"]["nakit_akis"]["kum"]["yatirim"] = -560.0 * MN
    y = bk.hesapla("NETAS", k, "Teknoloji", bugun=BUGUN)["yatirim"]
    assert y[0]["ad"] == "Yatırım" and y[0]["metin"].startswith("yılın ilk 9 ayında 3,1 mr")


def _cumle(bas, son, **kalem):
    """Tek dönemlik köprüden cümle; kasadan geçmeyen etki farktan bulunur (köprü hep tutar)."""
    t = {x: 0.0 for x in ("is", "sermaye", "yatirim", "faiz", "ortak", "diger_yatirim")} | {k: v * 1e9 for k, v in kalem.items()}
    t["artik"] = (bas - son) * 1e9 - sum(t.values())
    t |= {"_alacak": 0.0, "_stok": 0.0, "tedarik": 0.0, "_geri_alim": 0.0, "_temettu": 0.0}
    return bk.cumle([{"ad": "2025", "bas": bas * 1e9, "son": son * 1e9}], t, "Ulaştırma")[1]


def test_nakit_fazlasi_varken_yetmedi_denmez():
    """THYAO: kasaya giren para çıkandan fazla, net borcu yalnız kasadan geçmeyen etkiler büyütmüş (28.12.2026)."""
    m = _cumle(276, 697, **{"is": 317, "sermaye": 6.6, "yatirim": -158.8, "faiz": 92.4, "ortak": -9.7, "diger_yatirim": -79.9})
    assert m == ("Artışın nedeni kur farkı ve kiralama gibi kasadan geçmeyen etkiler (589 milyar TL); "
                 "borçlanma hariç kasaya giren para çıkandan 168 milyar TL fazlaydı.")


@pytest.mark.parametrize("son, kalem, var, yok", [
    (150, {"is": 40, "yatirim": -80}, "yatırım harcaması (80,0 milyar TL) büyüttü; işten kazanılan 40,0 milyar TL bütün çıkışlara yetmedi", "Artışın"),
    (150, {"is": 80, "yatirim": -80}, "başa baştı", "yetmedi"),                                  # nakit sıfır, artış kasadan geçmeyen
    (100, {"is": 90, "yatirim": -60}, "çıkandan 30,0 milyar TL fazlaydı, net borç pek değişmedi", "yetmedi"),
    (100, {"is": 60, "yatirim": -90}, "bütün çıkışlara yetmedi", "dengeledi"),                   # borç aynı kaldı ama kasadan değil
    (150, {"is": -20, "yatirim": -30}, "büyüttü.", "kazanılan"),
])
def test_cumle_nakit_toplaminin_isaretine_uyar(son, kalem, var, yok):
    m = _cumle(100, son, **kalem)
    assert var in m and yok not in m
