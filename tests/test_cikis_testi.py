import numpy as np
import pandas as pd

from src import cikis_testi as ct
from src import kuzey_testi as kz


def _gunluk(noktalar: dict, bas="2018-01-01", bit="2022-12-31", cikti=False):
    gun = pd.bdate_range(bas, bit)
    out = {}
    for kod, n in noktalar.items():
        s = pd.Series(np.nan, index=gun)
        for t, f in n.items():
            s[s.index >= pd.Timestamp(t)] = f
        s = s.ffill().bfill()
        out[kod] = pd.DataFrame({"Open": s, "Close": s, "Volume": 1000.0})
    return out


def _tarihler(n=30, bas="2019-04-15"):
    return kz.kontrol_tarihleri(pd.Timestamp(bas), pd.Timestamp(bas) + pd.DateOffset(months=n - 1))


def _tufe(bas="2017-01-01", bit="2023-12-31", aylik=0.0):
    gun = pd.date_range(bas, bit, freq="W-FRI")
    return pd.Series((1 + aylik) ** (np.arange(len(gun)) * 12 / 52), index=gun)


def test_kural_tetik_yalniz_kardayken():
    assert not ct.kural_tetik("Z1", False, True, True, -0.6)
    assert ct.kural_tetik("Z1", True, True, False, None)
    assert ct.kural_tetik("Z2", True, False, True, None)
    # D1: fiyat >= 1.5 × adil  <=> potansiyel <= -1/3
    assert ct.kural_tetik("D1", True, False, False, -0.34)
    assert not ct.kural_tetik("D1", True, False, False, -0.30)
    assert not ct.kural_tetik("D2", True, False, False, -0.40)
    assert ct.kural_tetik("D2", True, False, False, -0.50)
    assert not ct.kural_tetik("DZ", True, False, False, -0.6)
    assert ct.kural_tetik("DZ", True, False, True, -0.4)
    assert not ct.kural_tetik("D1", True, False, False, None)   # adil değer yok: değerleme çıkışı yok
    assert not ct.kural_tetik("T", True, True, True, -0.9)


def test_karda_mi_tufe_ile():
    assert ct.karda_mi(0.25, 0.10)
    assert not ct.karda_mi(0.15, 0.10)
    assert not ct.karda_mi(0.5, None)


def test_pozisyon_zirve_ve_degerleme_cikisi():
    tar = _tarihler()
    # A: 10'dan Haziran'da 20'ye (zirve kırılımı), Eylül'de 15'e (zirveden %25 geri), sonra 30
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 20, "2019-09-01": 15, "2020-02-01": 30},
                 "B": {"2018-01-01": 10}})
    f = ct.Fiyatlar(g)
    pah = {t: pd.Series({"A": (-0.4 if t >= pd.Timestamp("2019-08-01") else 0.0), "B": 0.0}) for t in tar}
    p = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(), None, None, {})
    # kontrol günleri: 1=15.05, 2=15.06 (zirve kırıldı, kârda) -> Z1 k=2
    assert p.cikis["Z1"] == 2
    assert p.cikis["D1"] == 4          # 15.08: pahalılık -0.4 ve kârda (20/10)
    assert p.cikis["D2"] == 12         # -0.4 > -0.5: hiç tetiklenmez
    assert p.cikis["Z2"] == 5          # 15.09: 15 <= 20 × 0.85 ve kârda (+%50)
    assert p.cikis["DZ"] == 5
    assert p.cikis["T"] == 12
    assert abs(p.v[2] - 2.0) < 1e-9 and abs(p.v[12] - 3.0) < 1e-9
    # Z1 sonucu fonda (fon yok, TÜFE sabit -> çarpan 1): %+100; tutmak %+200
    assert abs(p.sonuc("Z1", "fon") - 1.0) < 1e-9
    assert abs(p.sonuc("T", "fon") - 2.0) < 1e-9
    # zamanlama: çıkış kazancı log(1) - log(3/2) < 0
    assert p.zamanlama(2, "fon") < 0 and p.zamanlama(12, "fon") == 0.0


def test_zararda_cikmaz_stop_yok():
    tar = _tarihler()
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 6, "2019-09-01": 4}})
    f = ct.Fiyatlar(g)
    pah = {t: pd.Series({"A": -0.9}) for t in tar}
    p = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(), None, None, {})
    assert all(p.cikis[k] == 12 for k in ct.KURALLAR)


def test_kardalik_tufeye_gore():
    tar = _tarihler()
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 13, "2020-06-01": 13}})
    f = ct.Fiyatlar(g)
    pah = {t: pd.Series({"A": -0.6}) for t in tar}
    # Yüksek enflasyon (aylık %3): %30 getiri bir süre sonra TÜFE + 10 puanın altında kalır
    p0 = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(aylik=0.0), None, None, {})
    p1 = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(aylik=0.03), None, None, {})
    assert p0.cikis["D2"] == 2                 # sıfır enflasyonda %30 kâr yeterli
    assert p1.cikis["D2"] == 2                 # 1. ay bilinen TÜFE ~%3: hâlâ kârda
    p2 = ct.pozisyon_kur("A", 3, 12, "G1", tar, f, pah, _tufe(aylik=0.03), None, None, {})
    assert p2.cikis["D2"] == 12                # 13'ten alındı: kâr yok


def test_yeni_hisseye_gecis_ve_fon():
    tar = _tarihler()
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 20},
                 "N": {"2018-01-01": 10, "2019-07-01": 15}})
    f = ct.Fiyatlar(g)
    pah = {t: pd.Series({"A": 0.0}) for t in tar}
    yeni = {t: ["N"] for t in tar}
    fon = _tufe(aylik=0.01)
    p = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(), None, fon, yeni)
    assert p.cikis["Z1"] == 2
    # 15.06'da N 10 -> ufuk sonunda 15: çarpan 1.5 × (1 - maliyet)
    assert abs(p.yeni[2] - 1.5 * (1 - ct.GECIS_MALIYETI)) < 1e-9
    assert p.fon[2] > 1.0
    assert abs(p.sonuc("Z1", "yeni") - (2.0 * 1.5 * (1 - ct.GECIS_MALIYETI) - 1)) < 1e-9


def test_borsadan_cikan_satilamaz_ve_kayipla_degerlenir():
    tar = _tarihler()
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 20}}, bit="2019-08-30")
    g["A"].attrs["borsadan_cikti"] = True
    f = ct.Fiyatlar(g)
    pah = {t: pd.Series({"A": 0.0}) for t in tar}
    p = ct.pozisyon_kur("A", 0, 12, "G1", tar, f, pah, _tufe(), None, None, {})
    assert abs(p.v[12] - 2.0 * 0.7) < 1e-9
    assert p.cikis["Z2"] == 12


def _sahte_pozlar(rng, n_ay=48, n_hisse=30, H=12):
    tar = _tarihler(n_ay + H + 1, bas="2019-01-15")
    ps = []
    for i in range(n_ay):
        for j in range(n_hisse):
            v = np.exp(np.cumsum(np.r_[0.0, rng.normal(0.01, 0.1, H)]))
            p = ct.Pozisyon(f"H{j}", tar[i], "G1", H, v, fon=np.ones(H + 1), yeni=np.ones(H + 1))
            p.tufe, p.bist = 0.1, 0.1
            for k in ct.KURALLAR:
                p.cikis[k] = H
            p.cikis["Z1"] = int(rng.integers(1, H + 1))   # bilgisiz çıkış
            ps.append(p)
    return ps


def test_rastgele_zamanlama_yansiz():
    """Bilgisiz (rastgele) çıkış kuralı %90'ı ancak ~%10 sıklıkla geçmeli (örtüşen pozisyon iyimserliği yok)."""
    gecen, yuzde = 0, []
    for s in range(20):
        ps = _sahte_pozlar(np.random.default_rng(s), n_ay=72, n_hisse=8)
        r = ct.rastgele_zaman(ps, "Z1", "fon", adet=100, tohum=s)
        yuzde.append(r["yuzdelik"])
        gecen += r["gecti"]
    assert gecen <= 5
    assert 0.25 < np.mean(yuzde) < 0.75


def test_bilgili_cikis_gecer():
    rng = np.random.default_rng(1)
    ps = _sahte_pozlar(rng, n_ay=72, n_hisse=8)
    for p in ps:      # her zaman en yüksek noktada çık
        p.cikis["Z1"] = int(np.argmax(p.v[1:]) + 1)
    r = ct.rastgele_zaman(ps, "Z1", "fon", adet=100)
    assert r["gecti"]


def test_degerlendir_kosullari():
    rng = np.random.default_rng(2)
    ps = _sahte_pozlar(rng, n_ay=72, n_hisse=8)
    for p in ps:
        p.cikis["Z1"] = int(np.argmax(p.v[1:]) + 1)
    d = ct.degerlendir(ps, "Z1", "fon", adet=50)
    assert d["kosul"]["ortalama"] and d["kosul"]["rastgele"]
    assert set(d["yarilar"]) == {a for a, _, _ in ct.YARILAR}


def test_calistir_ve_rapor_uctan_uca():
    tar = _tarihler(36)
    g = _gunluk({"A": {"2018-01-01": 10, "2019-06-01": 20, "2019-09-01": 15, "2020-02-01": 30},
                 "B": {"2018-01-01": 10, "2020-01-01": 12},
                 "C": {"2018-01-01": 10, "2019-05-01": 9}})
    kes = {}
    for t in tar:
        kes[t] = pd.DataFrame({"pahalilik": [-0.4, 0.1, 0.3], "al": [False, True, True],
                               "potansiyel": [-0.3, 0.2, 0.4], "likit": [True, True, True]},
                              index=["A", "B", "C"])
    s = ct.calistir(kes, g, _tufe(), None, None, tar[-1], adet=20)
    assert len(s["pozlar"][("G1", 12)]) == 3 * (len(tar) - 12)
    assert len(s["pozlar"][("G2", 6)]) == 2 * (len(tar) - 6)
    metin = ct.rapor(s)
    assert "yatırım tavsiyesi değildir" in metin and "Z1" in metin and "D1" in metin


def test_giris_listeleri():
    t = pd.Timestamp("2020-01-15")
    df = pd.DataFrame({"pahalilik": [0.1, np.nan, 0.2, 0.5], "al": [True, True, False, True],
                       "potansiyel": [0.3, 0.5, 0.1, 0.4], "likit": [True, True, True, False]},
                      index=list("ABCD"))
    g1, g2 = ct.giris_listeleri({t: df})
    assert g1[t] == ["A", "C"]
    assert g2[t] == ["B", "D", "A"]
