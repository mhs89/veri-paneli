from datetime import date

import pandas as pd

from src import birlesik_strateji as bs


def _kayit(tarih, mod="birlesik"):
    return {"tarih": tarih, "mod": mod, "dagilim": {"hisse": 0.6, "altin": 0.2, "fon": 0.2},
            "hisseler": [{"kod": "A", "fiyat": 10.0}, {"kod": "B", "fiyat": 20.0}],
            "fiyatlar": {"BIST100": 100.0, "altin": 1000.0, "fon": 1.0}}


def test_dengeleme_takvimi():
    assert bs.dengeleme_gerekli(date(2026, 12, 8), None)
    k = _kayit("2026-12-08")
    assert not bs.dengeleme_gerekli(date(2026, 12, 15), k)
    assert bs.dengeleme_gerekli(date(2027, 1, 4), k)
    assert not bs.dengeleme_gerekli(date(2027, 2, 1), _kayit("2027-01-04"))
    assert bs.dengeleme_gerekli(date(2027, 7, 5), _kayit("2027-01-04"))


def test_donem_getirisi_ve_temmuz_yalniz_bilgi():
    k = _kayit("2027-01-04")
    fiyat = {"A": 11.0, "B": 22.0, "BIST100": 130.0, "altin": 1000.0, "fon": 1.0}
    g = bs.donem_getirisi(k, fiyat)
    assert abs(g["strateji"] - 0.06) < 1e-9          # %60 × %10
    assert abs(g["sabit"] - 0.18) < 1e-9             # %60 × %30
    deger = bs.toplam_deger([k], fiyat)
    mod, neden = bs.mod_sec(date(2027, 7, 5), [k], deger)
    assert mod == "birlesik" and "yalnız bilgi" in neden and "gerisinde." in neden   # sepet kapanmaz (22.12.2026)
    assert "Ocak 2028" in neden
    assert "gerisinde değil" in bs.mod_sec(date(2027, 7, 5), [k], {**deger, "strateji": 2.0})[1]
    assert bs.mod_sec(date(2027, 1, 4), [k], deger) == ("birlesik", "")
    assert bs.mod_sec(date(2028, 1, 3), [_kayit("2027-07-05", "sabit")], deger)[0] == "sabit"


def test_portfoy_birlesik_uygula():
    from src.portfoy import _birlesik_uygula
    h = _kayit("2027-01-04")
    r = {"kod": "C", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 1, 6))
    assert r["oneri"] == "ÇIK" and r["birlesik_listede"] is False
    r = {"kod": "C", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 3, 1))
    assert r["oneri"] == "TUT" and r["uyarilar"]
    r = {"kod": "A", "oneri": "TUT", "gerekce": "x", "uyarilar": []}
    _birlesik_uygula(r, h, date(2027, 1, 6))
    assert "listesinde" in r["gerekce"]


def test_rapor_metni():
    m = bs.rapor({**_kayit("2026-12-08"), "reel_faiz": 0.06}, {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0},
                 date(2026, 12, 8), "")
    assert "Ocak 2027" in m and "%60 hisse" in m


def test_kapiya_gore_dagilim_tek_kural():
    from src import birlesik_strateji as bs
    d = {"hisse": 0.4, "altin": 0.2, "fon": 0.4}
    # Bağlı değilse dağılım aynen kalır ama kapı kapalıyken açıklama verilir
    g, notu = bs.kapiya_gore_dagilim(d, "dusus", bagli=False)
    assert g == d and "kapıdan bağımsız" in notu
    # Bağlıysa kapı kapalıyken hisse payı fona geçer
    g, notu = bs.kapiya_gore_dagilim(d, "dusus", bagli=True)
    assert g == {"hisse": 0.0, "altin": 0.2, "fon": 0.8} and "katılım fonunda" in notu
    # Kapı açıksa hiçbir şey değişmez
    assert bs.kapiya_gore_dagilim(d, "yukselis", bagli=True) == (d, "")


def test_fon_kodu_ayikla():
    from src import birlesik_strateji as bs
    assert bs.fon_kodu_ayikla("Katılım fonu (PPK)") == "PPK"
    assert bs.fon_kodu_ayikla(None) is None and bs.fon_kodu_ayikla("Katılım fonu") is None


def test_sepet_takip_listesinden_canli_skorla():
    takip = pd.DataFrame({"kod": [f"H{i}" for i in range(12)], "skor": [4.9 - i * 0.1 for i in range(12)]})
    b30 = {"H0", "H1", "H2", "H3", "H4", "H5", "H6", "H7"}
    secim, skor = bs.sepet_sec(takip, b30)
    assert secim == ["H0", "H1", "H2", "H3", "H4", "H5", "H8", "H9", "H10", "H11"]   # 6 BIST 30 + 4 diğer
    assert skor["H0"] == 4.9
    # listede 10'dan az hisse varsa sepet o kadar hisse tutar, boşsa boş
    assert bs.sepet_sec(takip.head(3), b30)[0] == ["H0", "H1", "H2"]
    assert bs.sepet_sec(takip.head(0), b30)[0] == []


def test_rapor_takip_kaynakli_kayit_fiyatsiz_hisse():
    k = {**_kayit("2026-12-08"), "reel_faiz": 0.06, "kaynak": "takip",
         "hisseler": [{"kod": "A", "fiyat": None, "puan": 4.2, "bist30": False}]}
    m = bs.rapor(k, {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0}, date(2026, 12, 12), "")
    assert "| A | Diğer |" in m and "4.20" in m


def test_sepet_sektor_siniri():
    takip = pd.DataFrame({"kod": [f"H{i}" for i in range(12)], "skor": [4.9 - i * 0.1 for i in range(12)]})
    b30 = {"H0", "H1", "H2", "H3", "H4", "H5", "H6", "H7"}
    harita = {"H0": "Banka", "H1": "Banka", "H2": "Banka", "H3": "Banka", "H8": "Gıda"}
    secim, _ = bs.sepet_sec(takip, b30, harita, 2)
    assert secim == ["H0", "H1", "H4", "H5", "H6", "H7", "H8", "H9", "H10", "H11"]   # H2, H3 üçüncü ve dördüncü banka
    assert bs.sepet_sec(takip, b30, harita, None)[0] == bs.sepet_sec(takip, b30)[0]   # sınır yoksa eski kural
    assert bs.sepet_sec(takip, b30, {}, 2)[0] == bs.sepet_sec(takip, b30)[0]          # harita yoksa eski kural
    assert bs.sektor_siniri() == 2


def test_sepet_sektoru_asil_ise_gore(monkeypatch):
    """FROTO resmi olarak 'Metal eşya, makine'de olsa da sepette Otomotiv üreticileri sayılır (12.12.2026)."""
    from src import adil_aralik as aa
    harita = aa.is_sektoru_haritasi({"FROTO": "Metal eşya, makine", "ASTOR": "Metal eşya, makine", "AKBNK": "Banka"})
    assert harita["FROTO"] == "Otomotiv üreticileri" and harita["AKBNK"] == "Banka"
    assert harita["FROTO"] != harita["ASTOR"]


def test_hisse_basina_pay_en_cok_onda_bir_bos_yer_fonda():
    """23.12.2026 denetimi: testte 10 yer vardı, boş yer fonda duruyordu; canlı 5 hisseye %20'şer veriyordu."""
    assert bs.hisse_orani(5) == (0.1, 0.5) and bs.hisse_orani(10)[0] == 0.1 and abs(bs.hisse_orani(10)[1]) < 1e-9
    assert bs.hisse_orani(0) == (0.0, 1.0) and bs.hisse_orani(4, None) == (0.25, 0.0)   # eski kayıt kendi kuralıyla ölçülür
    k = {**_kayit("2027-01-04"), "hisse_ustu": bs.HISSE_USTU}
    g = bs.donem_getirisi(k, {"A": 11.0, "B": 22.0, "BIST100": 100.0, "altin": 1000.0, "fon": 1.1})
    fon = 0.1 * (1 - 0.175)
    assert abs(g["strateji"] - (0.6 * 0.2 * 0.1 + (0.2 + 0.6 * 0.8) * fon)) < 1e-9
    m = bs.rapor({**k, "reel_faiz": 0.03}, {"strateji": 1.0, "sabit": 1.0, "bist100": 1.0}, date(2027, 1, 4), "")
    assert "| A | BIST 100 | %6 |" in m and "boş kalan %48 katılım fonunda" in m and "alım talimatı değildir" in m
