"""Ortağına ne verdi, ondan ne istedi (src/ortak_para.py, src/bedelli.py). Form metinleri KAP'tan kısaltıldı (NETAS 1696536, SKBNK 1695690,
SASA 1290545, BAGFS 1583195)."""
from datetime import date

import pytest

from src import bedelli as bd, geri_alim as ga, ortak_para as op

BUGUN = date(2026, 12, 28)
UST = ("Özet Bilgi {ozet} Yapılan Açıklama Güncelleme mi ? Evet Yönetim Kurulu Karar Tarihi {karar} Kayıtlı Sermaye Tavanı (TL) 0 Mevcut Sermaye (TL) "
       "64.864.800 Ulaşılacak Sermaye (TL) 259.459.200 ")
BASLIK = ("Pay Grup Bilgileri Mevcut Sermaye (TL) Rüçhan Hakkı Kullanım Tutarı (TL) Rüçhan Hakkı Kullanım Oranı (%) Rüçhan Hakkı Kullandırma Fiyatı (TL) "
          "Verilecek Menkul Grubu ")
NETAS = (UST.format(ozet="Bedelli", karar="25.08.2026") + bd.BEDELLI + " " + BASLIK +
         "A Grubu, İşlem Görmüyor, TRENTAS00012 33.081.048 99.243.144,000 300,00000 1,00 A Grubu A Grubu, TRENTAS00012 Nâma B Grubu, NETAS, "
         "TRANETAS91H6 31.783.752 95.351.256,000 300,00000 1,00 B Grubu Mevcut Sermaye (TL) TOPLAM 64.864.800 194.594.400,000 300,00000 "
         "Para Birimi TRY Bildirilmesi Gereken Diğer Hususlar Ana Sözleşmenin Sermaye Maddesinin Tadiline İlişkin SPK Başvuru Tarihi 25.08.2026 "
         "SPK Başvuru Tarihi 25.08.2026 Ek Açıklamalar 64.864.800 TL sermayenin %300 artırılması")
TAHSISLI = (UST.format(ozet="Tahsisli", karar="08.02.2024") + bd.TAHSISLI + " Pay Grup Bilgileri Mevcut Sermaye (TL) SASA, TRASASAW91E4 5.321.653.794,1 "
            "88.360.324 1,66039 TOPLAM 5.321.653.794,1 88.360.324,000 1,66039 Bildirilmesi Gereken Diğer Hususlar Ek Açıklamalar x")
MS = 86_400_000


def _ms(g: str) -> int:
    return (date.fromisoformat(g) - date(1970, 1, 1)).days * MS


def _isy(g, tur, **k):
    return {"SHHE_TARIH": _ms(g) if g else -62135596800000, "SHT_KODU": tur, **k}


def test_form_bedelliyi_ve_tahsisliyi_ayirir():
    o = bd.form_oku(NETAS)
    assert (o["karar"], o["bedelli"]["tutar"], o["bedelli"]["oran"], o["bedelli"]["fiyat"], o["tahsisli"]) == ("2026-08-25", 194594400.0, 300.0, [1.0], None)
    o = bd.form_oku(TAHSISLI)
    assert o["bedelli"] is None and o["tahsisli"]["tutar"] == 88360324.0
    b = bd.form_oku(NETAS.replace("300,00000 1,00", "1.000,00000 1,00"))      # BAGFS: binlik noktalı oran
    assert b["bedelli"]["fiyat"] == [1.0]
    assert bd.form_oku("başka bir metin") is None


def test_isyatirim_satirlari_turune_gore():
    l = op.isy_sadelestir([
        _isy("2024-04-24", "04", SHHE_NAKIT_TM_TUTAR=100.0), _isy("2023-01-05", "05", SHHE_NAKIT_TM_TUTAR=7.0, SHHE_BDSZ_IK_TUTAR=50.0),
        _isy("2025-04-16", "01", SHHE_BDLI_TUTAR=4800.0, SHHE_BDLI_NOM_TUTAR=2000.0), _isy("2025-05-16", "79", SHHE_BDLI_TUTAR=-1600.0, SHHE_BDLI_NOM_TUTAR=2000.0),
        _isy("2025-06-19", "78", SHHE_BDLI_TUTAR=-6400.0, SHHE_BDLI_NOM_TUTAR=-1000.0), _isy("2024-05-01", "02", SHHE_BDSZ_IK_TUTAR=9.0),
        _isy("2024-05-24", "07", SHHE_RHK_ORAN=1.66), _isy(None, "01", SHHE_BDLI_TUTAR=10.0, SHHE_BDLI_NOM_TUTAR=1000.0), _isy("2010-01-01", "04", SHHE_NAKIT_TM_TUTAR=1.0)])
    assert [r["g"] for r in l] == ["2023-01-05", "2024-04-24", "2024-05-24", "2025-04-16", "2025-05-16", None]      # bedelsiz, azaltım ve eski kayıt yok
    s = op.hesapla("X", {"isy": {"X": l}, "surec": {}, "geri": {}}, bugun=BUGUN)
    assert s["temettu"] == {"tl": 107.0, "kez": 2} and s["istedi"] == (4800 - 1600) * 2.0 and s["bedelli"]["kez"] == 1      # satılamayan düşülür
    assert s["tahsisli"]["kez"] == 1 and s["tahsisli"]["pay"] == pytest.approx(1 - 1 / 1.0166) and s["reel"] is False


def test_enflasyon_tarihine_gore():
    t = {"2023Q3": 90.0, "2023Q4": 100.0, "2024Q1": 121.0, "2024Q2": 200.0}
    assert op.endeks("2024-02-15", t) == pytest.approx(110, abs=.5) and op.endeks("2024-03-31", t) == pytest.approx(121, abs=1)
    assert op.endeks("2024-09-01", t) == 200.0 and op.endeks("2022-01-01", t) is None
    d = {"isy": {"X": [{"g": "2023-12-30", "x": "04", "t": 10.0}, {"g": "2024-08-01", "x": "04", "t": 10.0}]}, "surec": {}, "geri": {}}
    assert op.hesapla("X", d, tufe=t, bugun=BUGUN)["temettu"]["tl"] == pytest.approx(20 + 10, abs=.2)


def _surec(**k):
    return {"karar": "2026-08-25", "ilk": "2026-08-25", "son": "2026-11-10", "tutar": [194594400.0], "oran": 300.0, "fiyat": 1.0, "bas": None, "bitis": None,
            "geri": None, "no": "1"} | k


TARIHSIZ = [{"g": None, "x": "01", "b": 194594400.0, "f": 1.0}]


def test_suren_bedelli_iki_kaynakla():
    assert op.bekleyen(TARIHSIZ, [_surec()], BUGUN)["oran"] == 300.0
    assert op.bekleyen([], [_surec()], BUGUN) is None                              # İş Yatırım doğrulamıyor, karar da yeni değil
    assert op.bekleyen([], [_surec(son="2026-12-20")], BUGUN)                      # yeni karar: İş Yatırım henüz yazmamış olabilir
    assert op.bekleyen(TARIHSIZ, [_surec(geri="2026-11-30")], BUGUN) is None       # HUNER, HUBVC: vazgeçildi
    assert op.bekleyen([{"g": "2026-11-20", "x": "01", "b": 194594400.0, "f": 1.0}], [_surec()], BUGUN) is None      # yapıldı
    assert op.bekleyen(TARIHSIZ, [_surec(son="2025-06-16")], BUGUN) is None        # bir yıldan çok sessiz
    acik = op.bekleyen([], [_surec(bas="2026-12-20", bitis="2027-01-05")], BUGUN)
    assert acik["bas"] == "2026-12-20" and "şu an para topluyor" in op.yazi(_sonuc(bekleyen=acik))["yargi"]
    assert op.bekleyen(TARIHSIZ, [_surec(bas="2026-10-20", bitis="2026-11-05")], BUGUN) is None
    yeni = _surec(karar="2026-12-01", ilk="2026-12-01", son="2026-12-02", oran=100.0, tutar=[64864800.0])
    assert op.bekleyen(TARIHSIZ, [_surec(geri="2026-11-30"), yeni], BUGUN)["oran"] == 100.0      # yalnız son karar geçerli


def test_primli_artirimda_fiyat_kaptan():
    d = {"isy": {"F": [{"g": "2024-12-17", "x": "01", "b": 151020000.0, "f": 1.0}]}, "geri": {},
         "surec": {"F": [_surec(karar="2024-11-25", son="2025-02-01", tutar=[151020000.0], fiyat=6.0)]}}
    assert op.hesapla("F", d, bugun=BUGUN)["istedi"] == 151020000.0 * 6 and op.hesapla("F", d | {"surec": {}}, bugun=BUGUN)["istedi"] == 151020000.0


def test_vazgecme_bildirimleri():
    assert op.bildirim_turu("Hak Kullanım Süreç İptal Bildirimi", "Bedelli Sermaye Artırımı Sürecinin Sona Erdirilmesi Hk.") == "i"
    assert op.bildirim_turu("Hak Kullanım Süreç İptal Bildirimi", "Tahsisli Sermaye Artırımı Başvurusu Süreç İptali Hk.") is None
    assert op.bildirim_turu("Özel Durum Açıklaması", "Bedelli Sermaye Arttırım Kararının geri çekilmesi Hk.") == "i"
    assert op.bildirim_turu(bd.KONU, "x") == "s" and op.bildirim_turu("Payların Geri Alınmasına İlişkin Bildirim", "") == "g"
    assert op.bildirim_turu("Özel Durum Açıklaması", "Yeni iş") is None
    l = [_surec(karar="2025-12-18"), _surec(karar="2026-09-25")]
    op.iptal_ekle(l, "2026-09-25")      # ALKA: eskisini bırakıp aynı gün yeni karar aldı
    assert [s["geri"] for s in l] == ["2026-09-25", None]
    l = []
    op.surec_ekle(l, "1", "2026-08-25", "Karar", bd.form_oku(NETAS))
    op.surec_ekle(l, "2", "2026-11-10", "Bedelli kararının yürürlükten kaldırılması", bd.form_oku(NETAS))
    assert len(l) == 1 and l[0]["geri"] == "2026-11-10" and l[0]["ilk"] == "2026-08-25" and l[0]["fiyat"] == 1.0


GERI = ("Yönetim Kurulu Karar Tarihi 03.11.2026 Geri Alıma Konu Pay Miktarı (Nominal TL) 85.000.000 Ödenecek Azami Tutar (TL) 11.000.000.000 Geri Alım "
        "İşlemlerinin Detayları X, TRAGARAN91N1 04.11.2026 1.000 0,001 100 - X, TRAGARAN91N1 04.11.2026 500 0,0005 102 - X, TRAGARAN91N1 "
        "05.11.2026 2.000 0,002 {f} - X, TRAGARAN91N1 06.11.2026 {n} 0,002 101 - Ek Açıklamalar .")


def test_geri_alim_gunleri_ve_yazim_hatasi():
    g = op.geri_alim_gunluk(GERI.format(f="101", n="2.000"))
    assert g == {"2026-11-04": [1500.0, 151000.0], "2026-11-05": [2000.0, 202000.0], "2026-11-06": [2000.0, 202000.0]}
    assert "2026-11-06" not in op.geri_alim_gunluk(GERI.format(f="101", n="20.000"))      # nominal, sermaye oranıyla tutmuyor
    kayit: dict = {}
    op.geri_ekle(kayit, op.geri_alim_gunluk(GERI.format(f="101.000", n="2.000")))         # 101 yerine 101.000 (HRKET, LIDER)
    piyasa = {"2026-11-03": 100.0}
    assert op.fiyat_ayikla(kayit, piyasa, {}) == ["2026-11-05"] and set(kayit) == {"2026-11-04", "2026-11-06"}
    op.geri_ekle(kayit, g)                                                                 # sonraki bildirim doğrusunu yazar
    assert op.fiyat_ayikla(kayit, piyasa, {}) == [] and sum(v[1] for v in kayit.values()) == 555000
    assert op.fiyat_ayikla({"2026-11-04": [10.0, 3000.0]}, piyasa, {"2026-12-01": 3.0}) == []      # Yahoo eski fiyatı bölünmeyle düşürmüş
    assert op.fiyat_ayikla({"2023-01-04": [10.0, 1000.0]}, {}, {}) == ["2023-01-04"]        # sınanamayan gün alınmaz


def _akis(**k):
    return {x: k.get(x) for x in ("cfo", "cfi", "cff", "sermaye_ihtiyaci", "yatirim", "faiz_f")}


def _rapor(kasa=10.0, kisa=100.0, oz=50.0, cfo=5.0, yat=-40.0):
    o = {"bicim": "genel", "ay": 12, "bitis": "2025-12-31", "nakit_akis": {"kum": _akis(cfo=cfo, sermaye_ihtiyaci=0.0, yatirim=yat), "kum0": None},
         "bil": {"nakit": kasa, "fin_yatirim": 0.0, "borc_kv": kisa, "borc_uv_kv": 0.0, "varlik": 400.0, "ozkaynak_toplam": oz}}
    return {"son": o, "yil": None}


def test_isaretler():
    bed = [{"g": "2025-02-01", "x": "01", "b": 1.0, "f": 1.0}]
    assert op.isaretler(_rapor(), 1.0, bed, BUGUN) == ["vade", "nakit", "ozkaynak", "gecmis"]
    assert op.isaretler(_rapor(kasa=200.0, oz=200.0), 1.0, [{"g": "2022-02-01", "x": "01", "b": 1.0}], BUGUN) == []
    assert op.isaretler({"son": {"bicim": "banka", "bil": {}}}, 1.0, bed, BUGUN) is None and op.isaretler(None, None, bed, BUGUN) is None


def _sonuc(**k):
    return {"durum": "tamam", "verdi": 0.0, "istedi": 0.0, "temettu": {"tl": 0.0, "kez": 0}, "geri": {"tl": 0.0, "belirsiz": False}, "bedelli": {"tl": 0.0, "kez": 0, "son": None},
            "tahsisli": {"kez": 0, "pay": 0.0}, "halka": None, "bekleyen": None, "isaret": [], "reel": True} | k


def test_yazi():
    y = op.yazi(_sonuc(bekleyen=op.bekleyen(TARIHSIZ, [_surec()], BUGUN), isaret=None))
    assert y["renk"] == "dusus" and "%300 bedelli artırma kararı aldı (25.08.2026)" in y["ek"] and "her 100 pay için 300 TL" in y["ek"] and y["isaret"] is None and y["tablo"] == [] and "bedelli yok" in y["ek"]
    assert op.bekleyen_gerekcesi(None) is None and "her 100 pay için 300 TL" in op.bekleyen_gerekcesi(op.bekleyen(TARIHSIZ, [_surec()], BUGUN))
    y = op.yazi(_sonuc(verdi=3e9, temettu={"tl": 3e9, "kez": 5}, istedi=1e9, bedelli={"tl": 1e9, "kez": 1, "son": "2024-01-01"}), 30e9)
    assert y["yargi"] == "Ortağına verdiği, istediğinden fazla." and y["tablo"][0] == ["Temettü verdi", "5 kez, 3,0 mr", "%10", "artis"]
    assert y["tablo"][1][1] == "yok" and len(y["tablo"]) == 3
    y = op.yazi(_sonuc(istedi=1e9, bedelli={"tl": 1e9, "kez": 1, "son": "x"}, geri={"tl": 0.0, "belirsiz": True}))
    assert "kıyaslanmadı" in y["yargi"] and y["tablo"][1][1] == "okunamadı"
    y = op.yazi(_sonuc(isaret=["vade", "gecmis"]))
    assert "100 şirketin 18'i" in y["isaret"][1] and "5'i" in y["isaret"][1] and not any("belirgin işaret yok" in n for n in y["notlar"])
    assert op.yazi(_sonuc(isaret=["vade"]))["isaret"] is None
    y = op.yazi(_sonuc(verdi=2e9, geri={"tl": 2e9, "belirsiz": False}, tahsisli={"kez": 10, "pay": 0.21}))       # SASA: geri alım var ama pay %21 küçülmüş
    assert y["yargi"] == "Ortağına para verdi ama yeni pay çıkarıp payını küçülttü." and y["renk"] == "uyarirenk" and y["tablo"][3][2:] == ["payın %21 küçüldü", "uyarirenk"]
    assert op.yazi(_sonuc(verdi=2e9, tahsisli={"kez": 1, "pay": 0.02}))["yargi"] == "Ortağına para verdi, hiç istemedi."


def test_gunluk_yenileme_eskiyi_korur():
    d = {"tarih": "2026-12-20", "isy": {"NETAS": TARIHSIZ, "B": [{"g": "2025-01-01", "x": "04", "t": 5.0}]}, "surec": {}, "geri": {}, "kuyruk": []}

    def isy(k):
        if k == "B":
            raise OSError("ağ yok")
        return [_isy(None, "01", SHHE_BDLI_TUTAR=194594400.0, SHHE_BDLI_NOM_TUTAR=1000.0)]
    liste = [{"no": "5", "kodlar": ["NETAS"], "gun": "2026-12-22", "tur": "s", "ozet": ""}, {"no": "6", "kodlar": ["B"], "gun": "2026-12-23", "tur": "g", "ozet": ""},
             {"no": "7", "kodlar": ["B"], "gun": "2026-12-24", "tur": "g", "ozet": ""}, {"no": "8", "kodlar": ["B"], "gun": "2026-12-24", "tur": "s", "ozet": ""}]
    okunan = []

    def geri(no):
        okunan.append(no)
        return GERI.format(f="101", n="2.000")

    def form(no):
        if no == "8":
            raise OSError("KAP kesti")
        return NETAS
    y = op.guncelle(d, BUGUN, ["NETAS", "B"], isy, lambda a, b: liste, form, geri, lambda k, g: ({"2026-11-05": 100.0}, {}))
    assert y["isy"]["B"] == d["isy"]["B"] and y["surec"]["NETAS"][0]["oran"] == 300.0 and okunan == ["7"]      # programın yalnız son bildirimi
    assert len(y["geri"]["B"]) == 3 and [x["no"] for x in y["kuyruk"]] == ["8"] 
    assert y["kap_tarih"] == "2026-12-28" and y["tarih"] == "2026-12-20"      # iki hisseden biri okunamadı: kayıt yenilenmiş sayılmaz
    y2 = op.guncelle(y, BUGUN, ["NETAS"], isy, lambda a, b: liste[:3], lambda no: NETAS, geri, lambda k, g: ({}, {}))
    assert y2["kuyruk"] == [] and okunan == ["7"] and len(y2["surec"]["B"]) == 1      # eski bildirim yenisinin üstüne yazmaz
    assert y2["tarih"] == "2026-12-28"
    iptal = [{"no": "9", "kodlar": ["NETAS"], "gun": "2026-12-26", "tur": "i", "ozet": ""}]
    assert op.guncelle(y, BUGUN, [], isy, lambda a, b: iptal, lambda no: NETAS, geri, None)["surec"]["NETAS"][0]["geri"] == "2026-12-26"


def test_depodaki_ilk_kayit():
    d = op.oku(op.ILK)
    assert len(d["isy"]) >= 600 and len(d["geri"]) >= 200 and d["tarih"] >= "2026-12-28"
    b = {k for k, s in d["surec"].items() if op.bekleyen(d["isy"].get(k, []), s, BUGUN)}
    assert "NETAS" in b and 15 <= len(b) <= 40 and not b & {"HUNER", "HUBVC", "VRGYO", "MERKO", "SKBNK"}
    s = op.hesapla("TUPRS", d, bugun=BUGUN)
    assert s["temettu"]["kez"] == 8 and s["istedi"] == 0 and s["bekleyen"] is None
    assert op.hesapla("YOKKI", d, bugun=BUGUN) == {"durum": "yok"} and op.hesapla("NETAS", {}, bugun=BUGUN) == {"durum": "yok"}
