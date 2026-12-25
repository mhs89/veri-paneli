"""Anlaşmanın tahmini brüt kârı: oranlar yalnız KAP raporundan, şüphede sayı yok (25.12.2026)."""
from datetime import date

import pytest

from src import anlasma_kari as ak, kap_denetimi as kd

BUGUN = date(2026, 12, 25)


def donem(satis, brut, gider=0.0):
    return {"satis": satis, "brut": brut, "genel_yonetim": -gider, "net": 1.0}


def rapor(kum, kum0=None, yil=None, ay=9, bicim="genel", bitis="2026-09-30", oz=(100.0, 100.0)):
    son = {"bicim": bicim, "ay": ay, "bitis": bitis, "baslangic": "2026-01-01", "kum": kum, "kum0": kum0,
           "bil0": {"ozkaynak_toplam": oz[0]}}
    y = {"bicim": bicim, "ay": 12, "bitis": "2025-12-31", "baslangic": "2025-01-01", "kum": yil, "bil": {"ozkaynak_toplam": oz[1]}} if yil else None
    return {"son": son, "yil": y, "gecen": None}


def test_gercek_rapor_alcatel():
    """KAP'ın 22.12.2026 taramasındaki gerçek rapor: 9 ay %5,9, 2025 %16,2, son 12 ay %12,2; 9 ayda 133 mn TL esas faaliyet zararı."""
    o = ak.oranlar(["ALCTL"], BUGUN, kd.depo_oku(kd.ILK), {})["ALCTL"]
    assert (round(o["alt"], 3), round(o["ust"], 3), round(o["ana"], 3)) == (0.059, 0.162, 0.122)
    assert round(o["zarar"] / 1e6) == -133 and o["zarar_ay"] == 9
    assert [round(x / 1e6) for x in ak.tahmin(903.9e6, o)] == [53, 146]


def test_oran_oynamadiysa_tek_rakam_son_12_ay():
    o = ak.hesapla(rapor(donem(900, 180, 50), donem(700, 140, 40), donem(1000, 210, 60)), BUGUN)
    assert o["alt"] == o["ust"] == pytest.approx((180 + 210 - 140) / (900 + 1000 - 700)) and o["zarar"] is None


def test_yil_sonu_ayni_paraya_cevrilir():
    """Enflasyon muhasebesinde yıl sonu raporu, şirketin kendi özkaynağını taşıdığı çarpanla son raporun TL'sine gelir."""
    o = ak.hesapla(rapor(donem(900, 90), donem(700, 70), donem(1000, 400), oz=(120.0, 100.0)), BUGUN)
    assert o["ana"] == pytest.approx((90 + 480 - 70) / (900 + 1200 - 700))
    assert (o["alt"], o["ust"]) == (pytest.approx(0.1), pytest.approx(0.4))


def test_son_12_ayda_zarar_da_isaretlenir():
    o = ak.hesapla(rapor(donem(900, 180, 100), donem(700, 140, 100), donem(1000, 200, 600)), BUGUN)
    assert o["zarar_ay"] == 12 and o["zarar"] == pytest.approx(180 - 100 + 200 - 600 - 140 + 100)


@pytest.mark.parametrize("r, neden", [
    (None, ak.RAPOR_YOK),
    ({"son": None}, ak.RAPOR_YOK),
    (rapor({"net": 1.0}, bicim="banka"), ak.FINANS),
    (rapor(donem(900, 180), donem(700, 140), donem(1000, 200), bitis="2026-03-31"), ak.ESKI),
    (rapor(donem(900, None), donem(700, 140), donem(1000, 200)), ak.BRUT_YOK),
    (rapor(donem(900, 950), donem(700, 140), donem(1000, 200)), ak.BRUT_YOK),                 # brüt kâr satıştan büyük olamaz
    (rapor(donem(900, 180), donem(1300, 140), donem(1000, 200)), ak.YIL_YOK),                 # 9 ay yılın tamamından büyük
    (rapor(donem(900, 180), donem(700, 140), donem(1000, 200), oz=(100.0, 300.0)), ak.YIL_YOK),   # rapor birbirine bağlanmıyor
    (rapor(donem(900, -90), donem(700, -70), donem(1000, -50)), ak.ZARARINA),
    (rapor(donem(900, -90), donem(700, 7), donem(1000, 10)), ak.ZARARINA),                     # yalnız geçen yıl kıl payı artıda
    (rapor(donem(900, 720), donem(700, 70), donem(1000, 100)), ak.OYNAK),
])
def test_suphede_sayi_yok(r, neden):
    o = ak.hesapla(r, BUGUN)
    assert o["neden"] == neden and "alt" not in o and ak.tahmin(1e6, o) is None


def test_yeni_halka_acilan_ayni_aylarla():
    o = ak.hesapla(rapor(donem(900, 180), donem(700, 154)), BUGUN)
    assert o["kisa_ay"] == 9 and o["alt"] == o["ust"] == pytest.approx(0.2)
    assert ak.hesapla(rapor(donem(300, 60), donem(200, 44), ay=3), BUGUN)["neden"] == ak.YIL_YOK      # üç ay yetmez


def test_oran_bir_donem_eksiye_dustuyse_aralik_eksiden_baslar():
    o = ak.hesapla(rapor(donem(900, -45), donem(700, 70), donem(1000, 200)), BUGUN)
    assert o["ana"] > 0 and o["alt"] == pytest.approx(-0.05) and ak.tahmin(1e9, o)[0] < 0


def test_kontrolden_gecmeyen_ve_yeni_bilancosu_okunmayan():
    r = rapor(donem(900, 180), donem(700, 140), donem(1000, 200))
    depo = {"rapor": {"IYI": {**r, "imza": "5-1"}, "YENI": {**r, "imza": "5-1"}, "KOTU": {**r, "imza": "5-1"}},
            "liste": {"IYI": {"5": [2026, 3, "2026-11-01"]}, "YENI": {"5": [2026, 3, "2026-11-01"], "9": [2026, 3, "2026-12-20"]},
                      "KOTU": {"5": [2026, 3, "2026-11-01"]}}}
    o = ak.oranlar(["IYI", "YENI", "KOTU", "YOK"], BUGUN, depo, {"KOTU": "tutmuyor"})
    assert "alt" in o["IYI"]
    assert [o[k]["neden"] for k in ("YENI", "KOTU", "YOK")] == [ak.YENI_RAPOR, ak.KONTROL, ak.RAPOR_YOK]
