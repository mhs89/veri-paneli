from datetime import date, datetime

import pandas as pd

from src import capraz_kontrol as ck

BUGUN = date(2026, 12, 9)  # çarşamba
DUN = date(2026, 12, 8)


def test_tutarli():
    s = {"kod": "TUPRS", "fiyat_uyg": 330.0, "tarih_uyg": DUN, "fiyat_tv": 330.0, "tarih_tv": DUN,
         "fiyat_yahoo": 331.0, "tarih_yahoo": DUN, "fk_isy": 4.9, "fk_yahoo": 4.93,
         "pddd_isy": 1.2, "pddd_yahoo": 1.22, "pd_isy": 635.8e9, "pd_yahoo": 635.8e9}
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "tutarlı" and d["aciklama"] == []
    assert ck.rozet(d) is None


def test_ayni_gun_fiyat_farki_supheli():
    s = {"kod": "AYGAZ", "fiyat_tv": 232.9, "tarih_tv": DUN, "fiyat_yahoo": 241.2, "tarih_yahoo": DUN}
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "şüpheli"
    assert "fark %3" in d["aciklama"][0] or "fark %3.6" in d["aciklama"][0]


def test_uygulama_fiyati_eski_ktlev():
    # KTLEV: uygulama dünkü 12,16'yı gösteriyor, kaynaklarda bugünün 13,30'u var
    s = {"kod": "KTLEV", "fiyat_uyg": 12.16, "tarih_uyg": DUN, "fiyat_tv": 13.30, "tarih_tv": BUGUN,
         "fiyat_yahoo": 13.30, "tarih_yahoo": BUGUN}
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "eski"  # farklı günlerin fiyatı şüpheli sayılmaz, eski sayılır
    assert "08.12.2026" in d["aciklama"][0] and "09.12.2026" in d["aciklama"][0]
    assert d["fiyat_tarihi"] == DUN
    baslik, _ = ck.rozet(d)
    assert "eski" in baslik


def test_islem_gormeyen_hisse():
    s = {"kod": "XYZ", "fiyat_tv": 10.0, "tarih_tv": date(2026, 11, 20),
         "fiyat_yahoo": 10.0, "tarih_yahoo": date(2026, 11, 20)}
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "eski" and "işlem görmüyor" in d["aciklama"][0]


def test_hafta_sonu_eski_sayilmaz():
    cuma = date(2026, 12, 4)
    s = {"kod": "A", "fiyat_tv": 10.0, "tarih_tv": cuma, "fiyat_yahoo": 10.0, "tarih_yahoo": cuma}
    assert ck.degerlendir(s, date(2026, 12, 7))["durum"] == "tutarlı"  # pazartesi sabahı


def test_oran_farki_dikkat_ve_doviz_raporlayan_atlanir():
    s = {"kod": "PGSUS", "fiyat_tv": 146.0, "tarih_tv": DUN, "fiyat_yahoo": 146.6, "tarih_yahoo": DUN,
         "fk_isy": 29.3, "fk_yahoo": 429.4, "pddd_isy": 0.6, "pddd_yahoo": 0.55}
    assert ck.degerlendir(s, BUGUN)["durum"] == "tutarlı"  # Yahoo oranı döviz raporlayanda güvenilmez
    s["kod"] = "ENJSA"
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "dikkat" and "F/K" in d["aciklama"][0]


def test_zarar_eden_fk_karsilastirilmaz():
    s = {"kod": "A", "fiyat_tv": 10.0, "tarih_tv": DUN, "fiyat_yahoo": 10.0, "tarih_yahoo": DUN,
         "fk_isy": -3.0, "fk_yahoo": 50.0}
    assert ck.degerlendir(s, BUGUN)["durum"] == "tutarlı"


def test_tek_kaynak():
    d = ck.degerlendir({"kod": "A", "fiyat_tv": 10.0, "tarih_tv": DUN}, BUGUN)
    assert d["durum"] == "tek kaynak"


def test_supheli_eskiden_once_gelir():
    s = {"kod": "A", "fiyat_uyg": 10.0, "tarih_uyg": DUN, "fiyat_tv": 12.0, "tarih_tv": BUGUN,
         "fiyat_yahoo": 13.0, "tarih_yahoo": BUGUN}
    d = ck.degerlendir(s, BUGUN)
    assert d["durum"] == "şüpheli" and len(d["aciklama"]) == 2


def test_nan_ve_bos_degerler_patlamaz():
    s = {"kod": "A", "fiyat_tv": float("nan"), "tarih_tv": None, "fiyat_yahoo": None, "fk_isy": float("nan")}
    assert ck.degerlendir(s, BUGUN)["durum"] == "tek kaynak"


def test_son_kapanislar_coklu_ve_tekli():
    idx = pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-09"])
    cok = pd.DataFrame({("Close", "A.IS"): [1.0, 2.0, None], ("Close", "B.IS"): [3.0, 4.0, 5.0]}, index=idx)
    cok.columns = pd.MultiIndex.from_tuples(cok.columns)
    s = ck._son_kapanislar(cok, ["A", "B", "C"], ".IS")
    assert s["A"] == (2.0, DUN) and s["B"] == (5.0, BUGUN) and "C" not in s
    tek = pd.DataFrame({"Close": [1.0, 2.0, 3.0]}, index=idx)
    assert ck._son_kapanislar(tek, ["A"])["A"] == (3.0, BUGUN)
    assert ck._son_kapanislar(None, ["A"]) == {}


def test_uret_kaynaklari_birlestirir(monkeypatch):
    monkeypatch.setattr(ck, "tv_fiyatlari", lambda k: {"A": (10.0, DUN), "B": (5.0, DUN)})
    monkeypatch.setattr(ck, "yahoo_fiyatlari", lambda k: {"A": (10.05, DUN), "B": (6.0, DUN)})
    monkeypatch.setattr(ck, "yahoo_oranlari", lambda k: {"A": {"fk": 5.0, "pddd": 1.0, "pd": 1e9}})
    ev = pd.DataFrame({"fk": [5.1], "pddd": [1.0], "piyasa_degeri_mn_tl": [1000.0]}, index=["A"])
    t = ck.uret(["A", "B", "A"], ev, bugun=BUGUN)
    assert set(t) == {"A", "B"}
    assert t["A"]["durum"] == "tutarlı" and t["B"]["durum"] == "şüpheli"
    md = ck.markdown(t, datetime(2026, 12, 9, 18, 45))
    assert "| B |" in md and "| A |" not in md and "09.12.2026 18:45" in md
    assert ck.ozet(t)["şüpheli"] == 1


def test_paket_ve_denetim_bolumu():
    from src import akil_sagligi, hazir_veri as hv

    tablo = {"B": ck.degerlendir({"kod": "B", "fiyat_tv": 5.0, "tarih_tv": DUN,
                                  "fiyat_yahoo": 6.0, "tarih_yahoo": DUN}, BUGUN)}
    ham = hv.paket_yaz({"dogrulama": (tablo, datetime(2026, 12, 9, 18, 45, tzinfo=hv.TR))})
    bolum = akil_sagligi.capraz_bolumu(ham)
    assert "## Çapraz veri kontrolü" in bolum and "| B |" in bolum
    assert akil_sagligi.capraz_bolumu(hv.paket_yaz({})) == ""
