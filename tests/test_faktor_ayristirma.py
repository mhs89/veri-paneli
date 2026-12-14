"""Emtia/makro faktör ayrıştırması: ölçülen katkı, 'açıklanamadı' kuralı, türetilmiş seriler ve ayarlar."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import faktor_ayristirma as fa
from src import hareket_analizi as ha


def _seriler(beta_brent: float = 0.5, n: int = 300, gurultu: float = 0.01, tohum: int = 1):
    rng = np.random.default_rng(tohum)
    gunler = pd.bdate_range("2025-01-01", periods=n)
    r_m = rng.normal(0, 0.01, n)
    r_b = rng.normal(0, 0.02, n)
    r_h = 0.8 * r_m + beta_brent * r_b + rng.normal(0, gurultu, n)
    def fiyat(r):
        return pd.Series(100 * np.cumprod(1 + r), index=gunler)
    return fiyat(r_h), fiyat(r_m), fiyat(r_b)


def _f(seri, tur="getiri", ad="Brent petrol", birim="$"):
    return {"seri": seri, "tur": tur, "ad": ad, "birim": birim}


def test_guclu_iliski_olculur_ve_katki_hesaplanir():
    hisse, endeks, brent = _seriler(beta_brent=0.6)
    bas, bit = hisse.index[-251], hisse.index[-1]
    s = fa.ayristir(hisse, endeks, {"brent": _f(brent)}, bas, bit)
    f = s["faktorler"][0]
    assert s["anlamli"] and f["anlamli"] and abs(f["t"]) > 2
    assert 0.4 < f["beta"] < 0.8
    beklenen = f["beta"] * (brent[bit] / brent[bas] - 1)
    assert abs(f["katki"] - beklenen) < 1e-12 and s["toplam_katki"] == f["katki"]
    assert "katkı" in fa.ozet_metni(s) and "Brent petrol" in fa.kisa_metin(s)


def test_iliski_yoksa_aciklanamadi_der_katki_uydurmaz():
    hisse, endeks, brent = _seriler(beta_brent=0.0, gurultu=0.03)
    s = fa.ayristir(hisse, endeks, {"brent": _f(brent)}, hisse.index[-251], hisse.index[-1])
    assert not s["anlamli"] and s["toplam_katki"] is None and s["faktorler"][0]["katki"] is None
    assert "açıklanamadı" in fa.ozet_metni(s)


def test_az_veri_varsa_hesaplamaz():
    hisse, endeks, brent = _seriler(n=60)
    assert fa.ayristir(hisse, endeks, {"brent": _f(brent)}, hisse.index[0], hisse.index[-1]) is None
    assert "ölçülemedi" in fa.ozet_metni(None)


def test_fark_turu_duzey_farkiyla_hesaplanir_ve_metin():
    gunler = pd.bdate_range("2025-01-01", periods=300)
    marj = pd.Series(np.linspace(20, 50, 300), index=gunler)
    d = fa.donem_degisimi(marj, "fark", gunler[0], gunler[-1])
    assert abs(d["degisim"] - 30) < 1e-9
    metin = fa.degisim_metni({"ad": "Dizel marjı", "tur": "fark", "birim": "$/varil", "donem": d})
    assert metin == "Dizel marjı 20,0 → 50,0 $/varil (+30,0)"


def test_turet_dizel_marji():
    g = pd.bdate_range("2026-01-01", periods=3)
    ham = {"HO=F": pd.Series([2.0, 2.5, 3.0], index=g), "BZ=F": pd.Series([60.0, 70.0, 80.0], index=g)}
    s = fa.turet({"HO=F": 42, "BZ=F": -1}, ham)
    assert list(s.round(6)) == [24.0, 35.0, 46.0]
    assert fa.turet({"HO=F": 42, "XX": -1}, ham) is None


def test_ayarlar_tupras_emsal_yok_ve_faktor_sirasi():
    ayar = fa.ayarlari_oku()
    assert fa.hisse_faktorleri("TUPRS", None, "Kimya, petrol, plastik", ayar) == ["brent", "dizel_marji"]
    assert fa.hisse_faktorleri("THYAO", "Havayolu", "Ulaştırma", ayar) == ["brent"]
    assert fa.hisse_faktorleri("BIMAS", "Gıda perakendesi", "Ticaret", ayar) == []
    assert "rafineri" in fa.emsal_yok_notu("tuprs", ayar)
    assert fa.emsal_yok_notu("THYAO", ayar) is None
    tanimli = set(ayar["seriler"])
    for grup in ayar["hisse"].values():
        for liste in grup.values():
            assert set(liste) <= tanimli and len(liste) <= 2
    for t in ayar["emtia"].values():
        assert t["hedef"] in tanimli and set(t["faktorler"]) <= tanimli


def test_seriler_getir_sahte_kaynaklarla():
    g = pd.bdate_range("2025-01-01", periods=10)
    def sahte_yf(semboller, donem="2y"):
        return {s: pd.Series(np.arange(10, dtype=float) + 1, index=g) for s in semboller if s != "TTF=F"}
    s = fa.seriler_getir(["brent", "dizel_marji", "dogalgaz", "abd_reel_faiz", "yok"], yf_getir=sahte_yf,
                         fred_getir=lambda kod: pd.Series([1.0, 1.1], index=g[:2]))
    assert set(s) == {"brent", "dizel_marji", "abd_reel_faiz"}  # TTF alınamadı, 'yok' tanımsız
    assert s["dizel_marji"]["tur"] == "fark" and float(s["dizel_marji"]["seri"].iloc[0]) == 41.0


def test_emsal_kontroluyle_sektor_etkisi_iki_kez_sayilmaz():
    rng = np.random.default_rng(3)
    gunler = pd.bdate_range("2025-01-01", periods=300)
    r_m, r_b = rng.normal(0, 0.01, 300), rng.normal(0, 0.02, 300)
    r_sektor = 0.5 * r_b + rng.normal(0, 0.005, 300)        # sektörün tamamı petrolden etkilenir
    r_h = r_m + r_sektor + rng.normal(0, 0.005, 300)          # hisse sektörle aynı
    f = lambda r: pd.Series(100 * np.cumprod(1 + r), index=gunler)  # noqa: E731
    emsaller = {"A": f(r_sektor + rng.normal(0, 0.002, 300)), "B": f(r_sektor + rng.normal(0, 0.002, 300))}
    kontrol = fa.emsal_ortanca_endeksi(emsaller)
    s_kontrolsuz = fa.ayristir(f(r_h), f(r_m), {"brent": _f(f(r_b))}, gunler[-251], gunler[-1])
    s_kontrollu = fa.ayristir(f(r_h), f(r_m), {"brent": _f(f(r_b))}, gunler[-251], gunler[-1], kontrol=kontrol)
    assert s_kontrolsuz["anlamli"]
    assert s_kontrollu["sektor_kontrollu"] and not s_kontrollu["anlamli"]


def test_emtia_aciklamasi_altin_dolar_ile():
    rng = np.random.default_rng(5)
    gunler = pd.bdate_range("2024-12-01", periods=520)
    r_d = rng.normal(0, 0.004, 520)
    r_a = -1.5 * r_d + rng.normal(0, 0.004, 520)
    f = lambda r: pd.Series(100 * np.cumprod(1 + r), index=gunler)  # noqa: E731
    seriler = {"ons_altin": _f(f(r_a), ad="Ons altın"), "dolar_endeksi": _f(f(r_d), ad="Dolar endeksi (DXY)", birim="")}
    r = fa.emtia_aciklamasi("Ons altın", seriler, 365)
    assert r["toplam"] is not None and r["sonuc"]["anlamli"]
    dxy = next(x for x in r["satirlar"] if x["anahtar"] == "dolar_endeksi")
    assert dxy["beta"] < 0 and dxy["kural"] in ("genel kurala göre olumlu", "genel kurala göre olumsuz")
    assert "Ons altın" in r["ozet"] and r["not"]
    assert fa.emtia_aciklamasi("Yok", seriler, 30) is None


def test_hareket_analizi_emtia_parcasi_ve_tupras_emsal_notu():
    hisse, endeks, brent = _seriler(beta_brent=0.7)
    hdf, edf = pd.DataFrame({"Close": hisse}), pd.DataFrame({"Close": endeks})
    s = ha.analiz(hdf, edf, {}, {}, [], gun=250, faktorler={"brent": _f(brent)},
                  emsal_notu="Borsada başka rafineri yok")
    adlar = [p["ad"] for p in s["parcalar"]]
    assert adlar == ["Piyasa", "Sektör", "Emtia/makro", "Şirkete özel"]
    sektor = s["parcalar"][1]
    assert sektor["deger"] == 0 and "rafineri" in sektor["aciklama"]
    emtia, ozel = s["parcalar"][2], s["parcalar"][3]
    assert emtia["deger"] is not None
    assert abs(s["toplam"] - (s["parcalar"][0]["deger"] + emtia["deger"] + ozel["deger"])) < 1e-9
    # Günlük dönemde emtia ölçülmez, katkı sayılmaz
    g = ha.analiz(hdf, edf, {}, {}, [], gun=1, faktorler={"brent": _f(brent)})
    e1 = next(p for p in g["parcalar"] if p["ad"] == "Emtia/makro")
    assert e1["deger"] is None and "Günlük" in e1["aciklama"]
    # Faktör yoksa eski üç parça
    assert [p["ad"] for p in ha.analiz(hdf, edf, gun=250)["parcalar"]] == ["Piyasa", "Sektör", "Şirkete özel"]


def _tz_seriler():
    rng = np.random.default_rng(11)
    n = 300
    ist = pd.bdate_range("2025-10-01", periods=n, tz="Europe/Istanbul")
    ny = pd.bdate_range("2025-10-01", periods=n, tz="America/New_York")
    r_b = rng.normal(0, 0.02, n)
    hisse = pd.Series(100 * np.cumprod(1 + 0.6 * r_b + rng.normal(0, 0.005, n)), index=ist)
    endeks = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, n)), index=ist)
    brent = pd.Series(60 * np.cumprod(1 + r_b), index=ny)
    return hisse, endeks, brent


def test_canli_veri_gibi_saat_dilimli_seriler_calisir():
    """Canlıda borsapy İstanbul, Yahoo New York saat dilimiyle döner; karşılaştırma TypeError vermemeli (10.12.2026)."""
    hisse, endeks, brent = _tz_seriler()
    s = fa.ayristir(hisse, endeks, {"brent": _f(brent)}, hisse.index[-251], hisse.index[-1])
    assert s is not None and s["anlamli"]
    r = ha.analiz(pd.DataFrame({"Close": hisse}), pd.DataFrame({"Close": endeks}), {}, {}, [], gun=250,
                  faktorler={"brent": _f(brent)})
    emtia = next(p for p in r["parcalar"] if p["ad"] == "Emtia/makro")
    assert emtia["deger"] is not None


def test_eksik_bos_none_veriler_cokertmez():
    hisse, endeks, brent = _tz_seriler()
    hdf, edf = pd.DataFrame({"Close": hisse}), pd.DataFrame({"Close": endeks})
    bos = {"brent": _f(pd.Series(dtype=float))}
    nanli = {"brent": _f(brent * np.nan)}
    none_seri = {"brent": {"seri": None, "tur": "getiri", "ad": "Brent"}}
    for faktorler in (bos, nanli, none_seri, {}, None):
        for gun in (1, 5, 21, 250):
            for endeks_df in (edf, None):
                r = ha.analiz(hdf, endeks_df, {"A": None, "B": hisse, "C": hisse * 1.01, "D": hisse * 0.99}, {}, [],
                              gun=gun, faktorler=faktorler, emsal_notu=None)
                assert r["toplam"] is not None
    kisa = ha.analiz(pd.DataFrame({"Close": hisse.tail(20)}), edf, {}, {}, [], gun=250, faktorler={"brent": _f(brent)})
    assert kisa["toplam"] is None
    assert fa.ayristir(pd.Series(dtype=float), endeks, {"brent": _f(brent)}, hisse.index[0], hisse.index[-1]) is None
    assert fa.emtia_aciklamasi("Ons altın", {"ons_altin": _f(pd.Series(dtype=float))}, 30) is None


def test_yavas_kaynak_bolumu_kilitlemez():
    import time
    t = time.time()
    s = fa.seriler_getir(["ons_altin", "abd_2y"], yf_getir=lambda x: (time.sleep(3), {})[1],
                         fred_getir=lambda k: (time.sleep(3), None)[1], sure=0.5)
    assert s == {} and time.time() - t < 2
