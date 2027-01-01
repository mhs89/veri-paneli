"""Kâr ve borç düzeliyor mu (src/toparlanma.py): kıyas dönemi, enflasyon, eksik veri, kayıt (ağ yok)."""
from datetime import date

import pytest

from src import bilanco_analisti as ba, hisse_dosyasi as hd, hisse_ekrani as he, kap_bilanco as kb, toparlanma as tp

BUGUN = date(2026, 11, 10)
TUFE = lambda h, k: 1.3 ** ((h[0] * 4 + h[1] - k[0] * 4 - k[1]) / 4)  # noqa: E731


def gelir(ana):
    return {"satis": 1000e6, "brut": ana + 200e6, "finans_brut": 0.0, "pazarlama": -100e6, "genel_yonetim": -100e6, "arge": 0.0, "amortisman": 10e6, "net": 1.0}


def bil(borc, oz=1000e6):
    return {"ozkaynak": oz, "ozkaynak_toplam": oz, "nakit": 0.0, "fin_yatirim": 0.0, "borc_kv": borc, "borc_uv_kv": 0.0, "borc_uv": 0.0}


def rapor(bitis, ana=None, ana0=None, borc=100e6, borc0=100e6, ay=9, oz0=900e6, **k):
    c = ay != 12
    return {"bicim": kb.GENEL, "nitelik": "Konsolide", "baslangic": f"{bitis[:4]}-01-01", "bitis": bitis, "ay": ay, "kum": gelir(ana or 0.0), "kum0": gelir(ana0 or 0.0),
            "ceyrek": gelir(ana) if c else None, "ceyrek0": gelir(ana0) if c and ana0 is not None else None, "bil": bil(borc), "bil0": bil(borc0, oz0),
            "bil0_tarih": f"{int(bitis[:4]) - 1}-12-31"} | k


def kayit(once=None, yil=None):
    """once: (a, a0) 2. çeyrek; yil: bir yıl önceki net borç."""
    d = {}
    if once:
        d["2026-06-30"] = {"a": once[0], "a0": once[1], "t": True, "b": 1.0}
    if yil is not None:
        d["2025-09-30"] = {"a": 1.0, "a0": 1.0, "t": True, "b": yil}
    return {"c": {"X": d}}


def sonuc(son, k, **a):
    return tp.hesapla("X", {"son": son, "yil": a.pop("yil", None), "dokuz": a.pop("dokuz", None)}, a.pop("sektor", None), a.pop("tufe", TUFE), k, a.pop("bugun", BUGUN))


@pytest.mark.parametrize("bitis,ay,once", [("2026-09-30", 3, "2026-06-30"), ("2026-03-31", 3, "2025-12-31"), ("2026-12-31", 12, "2025-12-31"),
                                           ("2026-05-31", 3, "2026-02-28"), ("2028-05-31", 3, "2028-02-29")])
def test_onceki_donem_sonu(bitis, ay, once):
    assert tp.once(bitis, ay) == once


@pytest.mark.parametrize("son,once,durum", [
    ((130e6, 100e6), (120e6, 100e6), "evet"), ((130e6, 100e6), (90e6, 100e6), "kısmen"), ((130e6, 100e6), (102e6, 100e6), "kısmen"),
    ((102e6, 100e6), (150e6, 100e6), "hayır"), ((60e6, 100e6), (150e6, 100e6), "hayır"), ((-20e6, -90e6), (-30e6, -80e6), "kısmen"),
    ((5e6, -90e6), (-30e6, -80e6), "evet"), ((-5e6, 90e6), (120e6, 100e6), "hayır")])
def test_kar_iki_ceyrek_ust_uste(son, once, durum):
    s = sonuc(rapor("2026-09-30", *son), kayit(once, 100e6))
    assert s["satirlar"][0]["durum"] == durum and s["satirlar"][0]["metin"].startswith("2. çeyrek ")


def test_enflasyon_muhasebesi_uygulamayanda_tufe_dusulur():
    """TL olarak %25 artış, %30 enflasyonda artış değildir."""
    son = rapor("2026-09-30", 125e6, 100e6)
    yil = rapor("2025-12-31", 1.0, 1.0, ay=12) | {"bil": bil(100e6, 900e6)}      # özkaynak iki raporda aynı: endeksleme yok
    once = {"c": {"X": {"2026-06-30": {"a": 200e6, "a0": 100e6, "t": False, "b": 1.0}, "2025-09-30": {"a": 1, "a0": 1, "t": False, "b": 100e6}}}}
    s = sonuc(son, once, yil=yil)
    assert s["satirlar"][0] == {"ad": s["satirlar"][0]["ad"], "durum": "hayır", "metin": "2. çeyrek +%54, 3. çeyrek −%4"}
    assert sonuc(son, once, yil=yil, tufe=ba._tufe_yok)["satirlar"][0]["durum"] == "ölçülemedi"       # TÜFE yoksa uydurulmaz


@pytest.mark.parametrize("b,b0,durum,parca", [
    (80e6, 100e6, "evet", "TL olarak −%20"), (110e6, 100e6, "kısmen", "TL olarak +%10, enflasyon düşülünce −%15"),
    (130e6, 100e6, "hayır", "enflasyon düşülünce neredeyse aynı"), (0.0, 100e6, "evet", "net borcu yok"),
    (50e6, -10e6, "hayır", "bir yıl önce net borcu yoktu"), (50e6, None, "ölçülemedi", "bir yıl önceki rakam yok"), (None, 1.0, "ölçülemedi", "okunamadı")])
def test_borc_bir_yil_oncesine_gore(b, b0, durum, parca):
    s = tp.borc_sorusu(b, b0, 1.3)
    assert s["durum"] == durum and parca in s["metin"]


def test_sisecam_gibi():
    """02.01.2027, KAP 3. çeyrek: ana iş zarara döndü, borç enflasyon kadar arttı."""
    s = sonuc(rapor("2026-09-30", -1801e6, 3480e6, 149716e6), kayit((1000e6, 2000e6), 114112e6))
    assert s["yargi"] == "Ana iş kârı artmıyor, borcu azalmıyor" and s["renk"] == "dusus"
    assert s["satirlar"][0]["metin"] == "2. çeyrek −%50, 3. çeyrek zarara döndü"


def test_eksik_veri_olculemedi():
    s = sonuc(rapor("2026-09-30", 130e6, 100e6), {})
    assert [x["durum"] for x in s["satirlar"]] == ["ölçülemedi"] * 2 and s["yargi"] == "Ölçülemedi"
    assert "önceki çeyreğin rakamı yok" in s["satirlar"][0]["metin"]
    assert sonuc(rapor("2026-09-30", 130e6, 100e6, 0.0), {})["yargi"] == "Ana iş kârı ölçülemedi, net borcu yok"


def test_uygulanmayan_ve_eski():
    assert sonuc(rapor("2026-09-30", 1.0, 1.0) | {"bicim": kb.BANKA}, {})["durum"] == "uygulanmaz"
    assert sonuc(rapor("2026-09-30", 1.0, 1.0), {}, sektor="Aracı kurum")["durum"] == "uygulanmaz"
    assert sonuc(rapor("2026-09-30", 1.0, 1.0), {}, bugun=date(2027, 6, 1))["durum"] == "yok"
    r = rapor("2026-09-30", 130e6, 100e6)
    r["kum"]["finans_brut"] = r["kum"]["brut"]
    s = sonuc(r, kayit((120e6, 100e6), 100e6), sektor="Holding")
    assert len(s["satirlar"]) == 1 and s["yargi"] == "Ana iş kârı iki çeyrektir artıyor" and len(s["notlar"]) == 2


def test_yil_sonunda_borc_ayni_rapordan():
    """Enflasyon muhasebesinde bil0 bugünün parasıyladır: TL kıyası için geri çevrilir. Dokuz aylık rapor önceki çeyreği de verir."""
    son = rapor("2026-12-31", 400e6, 300e6, 110e6, 130e6, ay=12)
    dokuz = rapor("2026-09-30", 120e6, 100e6)
    s = sonuc(son, {}, dokuz=dokuz, bugun=date(2027, 3, 1))
    assert "TL olarak +%10, enflasyon düşülünce −%15" in s["satirlar"][1]["metin"] and s["satirlar"][0]["durum"] != "ölçülemedi"
    assert s["notlar"] == ["4. çeyrek, 12 aydan 9 ay düşülerek bulundu; yaklaşıktır."]


def _kap(son, **r):
    liste = {"X": {"10": [2025, 3, "2025-11-01"], "11": [2025, 4, "2026-03-01"], "12": [2026, 1, "2026-05-05"], "13": [2026, 2, "2026-08-10"], "14": [2026, 3, "2026-11-05"]}}
    return {"liste": liste, "rapor": {"X": {"son": son, "yil": None, "gecen": None} | r}}


def test_gunluk_yenileme_yalniz_eksik_ceyregi_indirir():
    son, gecen = rapor("2026-09-30", 130e6, 100e6), rapor("2025-09-30", 90e6, 80e6, 77e6)
    inen = []

    def indir(no):
        inen.append(no)
        return {"13": rapor("2026-06-30", 120e6, 100e6, ay=6)}.get(no)
    d = tp.guncelle({}, _kap(son, gecen=gecen), indir, TUFE)
    assert inen == ["13"] and d["c"]["X"]["2026-06-30"]["a"] == pytest.approx(120e6) and d["c"]["X"]["2025-09-30"]["b"] == 77e6
    assert tp.guncelle(d, _kap(son, gecen=gecen), indir, TUFE)["c"] == d["c"] and inen == ["13"]
    assert sonuc(son, d)["satirlar"][0]["durum"] == "evet"


def test_dorduncu_ceyrek_dokuz_aylikla_kurulur_ve_hata_kaydi_bozmaz():
    son = rapor("2026-03-31", 130e6, 100e6, ay=3)
    sayfa = {"11": rapor("2025-12-31", 400e6, 300e6, ay=12), "10": rapor("2025-09-30", 50e6, 40e6)}
    d = tp.guncelle({}, _kap(son), sayfa.get, TUFE)
    assert d["c"]["X"]["2025-12-31"]["y"] and d["c"]["X"]["2025-12-31"]["a"] is not None

    def kapali(no):
        raise RuntimeError("KAP kapalı")
    d2 = tp.guncelle({}, _kap(son), kapali, TUFE)
    assert "2025-12-31" not in d2["c"]["X"]           # yarın yeniden denenir
    assert tp.guncelle({}, _kap(son), lambda no: None, TUFE)["c"]["X"]["2025-12-31"]["yok"]      # rapor gerçekten yok


def test_baska_nitelikte_rapor_karistirilmaz():
    son = rapor("2026-09-30", 130e6, 100e6)
    d = tp.guncelle({}, _kap(son), lambda no: rapor("2026-06-30", 1e6, 1e6, ay=6, oz0=5e6) | {"nitelik": "Konsolide Olmayan"}, TUFE)
    assert d["c"]["X"]["2026-06-30"]["a"] is None


def test_marj_satiri_yinelenmez():
    a = {"durum": "tamam", "olculer": {"marj": 0.02, "marj0": 0.05, "roe": 0.1, "enflasyon": 0.3}}
    assert [x["olcu"] for x in hd.sinirlar(a)] == ["Ana iş kâr marjı", "Özkaynak kârlılığı"]
    assert [x["olcu"] for x in hd.sinirlar(a, kar_yazildi=True)] == ["Özkaynak kârlılığı"]
    a["olculer"]["marj"] = 0.08          # marj iyiyken "altına inerse" uyarısı kalır
    assert [x["olcu"] for x in hd.sinirlar(a, kar_yazildi=True)] == ["Ana iş kâr marjı", "Özkaynak kârlılığı"]


def test_satir_yazimi():
    h = he.toparlanma_satirlari({"satirlar": [{"ad": "A<b", "metin": "3. çeyrek −%5", "durum": "hayır"}, {"ad": "B", "metin": "x", "durum": "ölçülemedi"}]})
    assert h[0] == ["A&lt;b", "3.&nbsp;çeyrek&nbsp;−\u2060%5", "<b class='dusus'>Hayır</b>"] and h[1][2] == "<b class='sonuk'>Ölçülemedi</b>"


def test_ilk_kayit_okunur():
    d = tp.oku(tp.ILK)
    assert len(d["c"]) > 500 and "2026-06-30" in d["c"]["SISE"] and "2025-09-30" in d["c"]["SISE"]
