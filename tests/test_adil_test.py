"""Adil yeniden test (src/adil_test.py): motor, ölçüler, ön kayıt ve sahte veriyle güç kontrolü."""
import numpy as np
import pandas as pd

from src import adil_test as at
from src import dogruluk as dg


def _hafta(n, bas="2010-01-01"):
    return pd.date_range(bas, periods=n, freq="W-FRI")


def test_portfoy_esit_agirlik_kayar_ve_maliyet_keser():
    idx = _hafta(6)
    R = pd.DataFrame({"A": [0, 0, 0.10, 0.10, 0, 0], "B": [0, 0, 0, 0, 0, 0]}, index=idx, dtype=float)
    nakit = pd.Series(0.0, index=idx)
    s = at.portfoy(R, {idx[0]: ["A", "B"]}, nakit, maliyet=0.004)
    # işlem 1 hafta sonra (idx[1]); maliyet: devir 1.0 × 0.002
    assert abs(s.loc[idx[1]] - 0.998) < 1e-12
    assert abs(s.iloc[-1] - 0.998 * (0.5 * 1.21 + 0.5)) < 1e-12


def test_portfoy_agirlikli_ve_bos_secim_nakitte():
    idx = _hafta(5)
    R = pd.DataFrame({"A": [0.0, 0.0, 0.10, 0.0, 0.0]}, index=idx)
    nakit = pd.Series(0.01, index=idx)
    s = at.portfoy(R, {idx[0]: {"A": 0.5}}, nakit, maliyet=0.0)
    assert abs(s.iloc[-1] - (0.5 * 1.10 + 0.5 * 1.01 ** 3)) < 1e-12
    bos = at.portfoy(R, {idx[0]: []}, nakit, maliyet=0.0)
    assert abs(bos.iloc[-1] - 1.01 ** 3) < 1e-12


def test_borsadan_cikan_once_kayip_sonra_nakit():
    idx = _hafta(5)
    g = pd.DataFrame({"A": [0.0, 0.05, np.nan, np.nan, np.nan]}, index=idx)
    nakit = pd.Series(0.01, index=idx)
    R = at.tutma_getirisi(g, {"A": idx[1]}, nakit)
    assert list(R["A"]) == [0.0, 0.05, at.AYRILIS, 0.01, 0.01]


def test_dengeleme_tarihleri_ocak_temmuz():
    idx = _hafta(120)
    t = at.dengeleme_tarihleri(idx, pd.Timestamp("2010-01-01"), pd.Timestamp("2011-12-31"))
    assert [(d.year, d.month) for d in t] == [(2010, 1), (2010, 7), (2011, 1), (2011, 7)]


def test_olcu_ve_hedef_karari():
    idx = _hafta(52 * 4)
    tufe = pd.Series(1.10 ** (np.arange(len(idx)) / 52), index=idx)
    iyi = pd.Series(1.25 ** (np.arange(len(idx)) / 52), index=idx)
    bas, bit = idx[0], idx[-1]
    o = at.olc(iyi, tufe, bas, bit)
    assert abs(o["yillik"] - 0.25) < 0.01 and o["acik_fark"] == 1.0
    kotu = at.olc(tufe, tufe, bas, bit)
    gecti, maddeler = at.hedef_karari(o, kotu, kotu, kotu, [(o, kotu), (o, kotu)])
    assert gecti and len(maddeler) == 4
    gecti, _ = at.hedef_karari(kotu, o, kotu, kotu, None)
    assert not gecti
    assert at.karar(True, {"gecti": False}) == "hedefe uygun, beceri kanıtı yok"
    assert at.karar(True, {"gecti": True}) == "GEÇTİ" and at.karar(False, None) == "geçmedi"


def test_rastgele_secim_kalibi_korur():
    rng = np.random.default_rng(1)
    t = pd.Timestamp("2020-01-03")
    ev = {t: list("ABCDEFGHIJ")}
    liste = at.rastgele_secimler(ev, {t: ["A", "B", "C"]}, rng)
    assert len(liste[t]) == 3 and set(liste[t]) <= set(ev[t])
    agirlik = at.rastgele_secimler(ev, {t: {"A": 0.6, "B": 0.4}}, rng)
    assert sorted(agirlik[t].values()) == [0.4, 0.6]


def test_sepet_agirlik_hafif_egik():
    ev = ["A", "B", "C", "D"]
    m = pd.Series({"A": 4, "B": 3, "C": 2, "D": 1.0})
    w = at.sepet_agirlik(m, m, m, ev, pd.Series(False, index=ev))
    assert abs(sum(w.values()) - 1) < 1e-12
    assert w["A"] > w["D"] and w["A"] / w["D"] <= 3 + 1e-9


def _sahte_evren(alfa: float, tohum: int, n_hisse=80, yil=12):
    """Haftalık sahte getiriler; her 6 ayda gizli bir işaret, en yüksek işaretli 10 hisse o 6 ay boyunca
    yılda `alfa` kadar fazla getiri alır. Strateji işareti görür (beceri), rastgele görmez."""
    rng = np.random.default_rng(tohum)
    idx = _hafta(52 * yil)
    kod = [f"H{i}" for i in range(n_hisse)]
    g = rng.normal(0.003, 0.05, size=(len(idx), n_hisse)) + rng.normal(0, 0.02, size=(len(idx), 1))
    tarihler = at.dengeleme_tarihleri(idx, idx[0], idx[-1])
    secim = {}
    for j, t in enumerate(tarihler):
        isaret = rng.normal(size=n_hisse)
        ust = np.argsort(-isaret)[:10]
        secim[t] = [kod[i] for i in ust]
        i0 = idx.get_loc(t) + 2
        i1 = idx.get_loc(tarihler[j + 1]) + 2 if j + 1 < len(tarihler) else len(idx)
        g[i0:i1, ust] += alfa / 52
    R = pd.DataFrame(g, index=idx, columns=kod)
    return R, secim, {t: kod for t in tarihler}, idx


def _beceri(alfa, tohum, adet=150):
    R, secim, ev, idx = _sahte_evren(alfa, tohum)
    nakit = pd.Series(0.0, index=idx)
    rng = np.random.default_rng(tohum + 1000)
    s = at.portfoy(R, secim, nakit)
    rast = [at.portfoy(R, at.rastgele_secimler(ev, secim, rng), nakit) for _ in range(adet)]
    return at.beceri(s, rast, idx[0], idx[-1], tekrar=300)


def test_guc_kontrolu_gercek_beceriyi_yakalar_sansi_gecirmez():
    """Ölçüt sonuçlardan önce sahte veride ayarlandı: yılda %12 gerçek üstünlük çoğunlukla yakalanmalı,
    hiç üstünlük yokken geçme oranı %95 eşiğine uygun olarak düşük kalmalı."""
    yakalanan = sum(_beceri(0.12, t)["gecti"] for t in range(8))
    sahte = sum(_beceri(0.0, 100 + t)["gecti"] for t in range(12))
    assert yakalanan >= 6
    assert sahte <= 2
    b = _beceri(0.12, 0)
    assert b["en_kucuk_fark"] > 0 and b["aralik"][0] is not None


def test_temettu_carpani_kuzey_icin():
    idx = _hafta(10)
    k = pd.DataFrame({"A": 0.0}, index=idx)
    k.iloc[5, 0] = 0.05
    f = at.temettu_carpani(k)
    assert abs(f("A", idx[2], idx[8]) - 1.05) < 1e-12
    assert f("A", idx[6], idx[8]) == 1.0 and f("YOK", idx[0], idx[9]) == 1.0


def test_on_kayit_adil_test_ve_rsi_kaydi_var():
    kayit = dg.on_kayit_oku()
    testler = [k.get("test") for k in kayit["kayitlar"]]
    assert dg.kayitli_mi("adil_test")
    assert "rsi_testi" in testler and "kaymak_testi" in testler
    k = [x for x in kayit["kayitlar"] if x.get("test") == "adil_test"][0]
    assert "%95" in k["olcut"] and "BIST 100" in k["olcut"]
