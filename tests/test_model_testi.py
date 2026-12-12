import numpy as np
import pandas as pd

from src import model_testi as mt
from src import temel_skor as ts
from src import temel_test as tt


def _veri(n=40, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2016-01-08", "2021-12-31", freq="W-FRI")
    kap = pd.DataFrame({f"H{i}": 10 * np.exp(np.cumsum(rng.normal(0.004, 0.04, len(idx)))) for i in range(n)}, index=idx)
    endeks = kap.mean(axis=1)
    mali = {f"H{i}": {k: {f"{y}Q{q}": (100 + 5 * i + 10 * y - 20160) * (q / 4 if k in tt.AKIS else 1)
                          for y in range(2015, 2022) for q in (1, 2, 3, 4)}
                      for k in ("satis", "brut", "faaliyet", "amortisman", "vergi_oncesi", "net", "cfo", "varlik",
                                "donen", "kvy", "nakit", "fin_borc", "ozkaynak")} for i in range(n)}
    harita = {f"H{i}": ["Banka", "Metal", "Gıda", "Enerji"][i % 4] for i in range(n)}
    return idx, kap, endeks, mali, harita


def test_kesit_skor_ve_sepet():
    idx, kap, endeks, mali, harita = _veri()
    fo = mt.fiyat_olculeri(kap, endeks)
    verim = pd.DataFrame(0.03, index=idx, columns=kap.columns)
    t = idx[-60]
    pay = {k: 1e9 for k in kap.columns}
    k = mt.kesit_skor(t, list(kap.columns), mali, pay, kap, fo, verim, harita, ts.kurallari_oku())
    assert k["skor"].notna().mean() > 0.5 and set(mt.GRUPLAR) <= set(k.columns)
    s = mt.sepet(k, k["skor"], 0.0, (3, 2), list(kap.columns[:10]))
    assert len(s) == 5 and abs(sum(s.values()) - 1) < 1e-9
    assert len([x for x in s if x in set(kap.columns[:10])]) <= 3
    a = mt.ayar_skoru(k, (0.2, 0.2, 0.2, 0.2, 0.2))
    assert a.dropna().between(1, 5).all()


def test_rotasyon_cikis_ve_rastgele():
    idx, kap, endeks, mali, harita = _veri()
    fo = mt.fiyat_olculeri(kap, endeks)
    tarihler = [idx[100], idx[113]]
    K = {}
    for t in tarihler:
        df = pd.DataFrame({"skor": 4.0, "bicak": False, "spek": False}, index=kap.columns)
        df["sektor"] = [harita[k] for k in df.index]
        K[t] = df
    sekt = {t: mt.sektor_puani(t, list(kap.columns), fo["getiri26"], harita) for t in idx}
    toplam = kap.pct_change().fillna(0)
    tufe = pd.Series(np.linspace(1, 2, len(idx)), index=idx)
    sec = mt.rotasyon(tarihler, idx, K, sekt, toplam, tufe, endeks, 2, 2, "E2", bit=idx[125])
    assert all(len(v) <= 4 for v in sec.values()) and len(sec[tarihler[0]]) == 4
    r = mt.rastgele_rotasyon(sec, tarihler, {t: list(kap.columns) for t in tarihler}, np.random.default_rng(1))
    assert {t: len(v) for t, v in r.items()} == {t: len(v) for t, v in sec.items()}


def test_bicak_holdout_yetersiz():
    idx, kap, endeks, mali, harita = _veri()
    t = idx[60]
    K = {t: pd.DataFrame({"bicak": [True] * 3 + [False] * 7}, index=list(kap.columns[:10]))}
    b = mt.bicak_holdout([t], idx, K, {t: list(kap.columns[:10])}, kap.pct_change())
    assert b["yeterli"] is False


def test_yogun_rotasyon_sektor_basina_bir_ve_degisim():
    idx, kap, endeks, mali, harita = _veri()
    fo = mt.fiyat_olculeri(kap, endeks)
    tarihler = [idx[100], idx[113]]
    K = {}
    for t in tarihler:
        df = pd.DataFrame({"skor": np.linspace(3.0, 5.0, len(kap.columns)), "bicak": False, "spek": False}, index=kap.columns)
        df["sektor"] = [harita[k] for k in df.index]
        K[t] = df
    sekt = {t: mt.sektor_puani(t, list(kap.columns), fo["getiri26"], harita) for t in idx}
    toplam = kap.pct_change().fillna(0) + 0.05          # hedef kısa sürede tutar: değişim olmalı
    tufe = pd.Series(1.0, index=idx)
    sec = mt.yogun_rotasyon(tarihler, idx, K, sekt, toplam, tufe, pd.Series(1.0, index=idx), 3, bit=idx[125])
    for v in sec.values():
        assert len(v) <= 3 and len({harita[x] for x in v}) == len(v)
    assert len(sec) > len(tarihler)
    r = mt.rastgele_yogun(sec, tarihler, {t: list(kap.columns) for t in tarihler}, np.random.default_rng(1))
    assert {t: len(v) for t, v in r.items()} == {t: len(v) for t, v in sec.items()}
    tut = kap * 1000
    ak = mt.akis_puani(idx[100], list(kap.columns), tut.rolling(13).mean(), tut.rolling(52).mean(), harita)
    assert len(ak) and ak.is_monotonic_decreasing
    d, o = mt.risk((1 + toplam.iloc[:, 0]).cumprod(), idx[0], idx[-1])
    assert d <= 0 and o >= 0


def test_adil_ust_ve_adil_cikis():
    idx, kap, endeks, mali, harita = _veri()
    kodlar = list(kap.columns)
    t = idx[100]
    df = pd.DataFrame({"skor": np.linspace(5.0, 3.6, len(kodlar)), "bicak": False, "spek": False,
                       "fk": np.linspace(5, 20, len(kodlar)), "pddd": 1.0, "roe": 0.2}, index=kodlar)
    df["sektor"] = [harita[k] for k in kodlar]
    ust = mt.adil_ust(df, kap.loc[t])
    assert ust.notna().any() and (ust[df["fk"] == df["fk"].min()] >= kap.loc[t, df["fk"].idxmin()]).all()
    tarihler = [idx[100], idx[113]]
    K = {tt: df for tt in tarihler}
    ev = {tt: kodlar for tt in tarihler}
    kap2 = kap.copy()
    kap2.iloc[104:] = kap2.iloc[104:] * 10                 # herkes adil değeri aşar
    yeni = mt.adil_cikisli(tarihler, idx, K, ev, kap2, (3, 2), None, "yeni", bit=idx[125])
    fon = mt.adil_cikisli(tarihler, idx, K, ev, kap2, (3, 2), 2, "fon", bit=idx[125])
    assert len(fon) > 2 and any(len(v) < 5 for v in fon.values())
    assert all(len(v) <= 5 for v in yeni.values())
    for v in fon.values():
        sek = [harita[x] for x in v]
        assert max(sek.count(s) for s in set(sek)) <= 2 if sek else True
    assert mt.sektor_siniri(["A", "B", "C"], pd.Series({"A": "x", "B": "x", "C": "x"}), 2) == ["A", "B"]


def test_ek_adaylar_dagilim_ve_pead():
    idx = pd.date_range("2008-01-04", "2025-12-26", freq="W-FRI")
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0.003, 0.04, len(idx)), index=idx)
    m = mt.oynaklik_carpani(r); assert (m <= 1).all() and (m > 0).all() and m.iloc[:50].eq(1).all()
    taban = {t: {"hisse": .6, "altin": .2, "fon": .2} for t in idx if t.month in (1, 7) and t.day <= 7}
    h = mt.dag_hedefleri(idx, taban, carpan=m)
    assert all(abs(sum(v.values()) - 1) < 1e-9 for v in h.values())
    reel = pd.Series(np.linspace(0.1, -0.05, len(idx)), index=idx)
    kar = [t for t in idx if t.month in (1, 4, 7, 10) and 15 <= t.day <= 21]
    fk = pd.Series(np.linspace(15, 5, len(kar)), index=kar)
    k, ac, s = mt.boga_kademesi(idx, reel, fk, kar)
    assert k.max() == 2 and ac >= 1
    h2 = mt.dag_hedefleri(idx, taban, kademe=k)
    assert all(abs(sum(v.values()) - 1) < 1e-9 and v["hisse"] <= 0.9 + 1e-9 for v in h2.values())
    p = mt.pead_tarihleri(idx, pd.Timestamp("2010-07-01"), pd.Timestamp("2012-12-31")); assert 8 <= len(p) <= 12, p
    sec = mt.pead_secim(p, idx, {t: ["A", "B"] for t in p}, {}, 8)
    assert all(v == [] for v in sec.values())


def test_esikli_dengeleme_ve_dusuk_oynaklik():
    idx = pd.date_range("2010-01-01", "2014-12-26", freq="W-FRI")
    rng = np.random.default_rng(3)
    vg = pd.DataFrame({"hisse": rng.normal(0.004, 0.05, len(idx)), "altin": rng.normal(0.003, 0.03, len(idx)),
                       "fon": 0.002}, index=idx)
    taban = {t: {"hisse": .6, "altin": .2, "fon": .2} for t in idx if t.month in (1, 7) and t.day <= 7}
    s0, n0 = mt.esikli_simule(vg, taban, None, idx[0], idx[-1])
    s1, n1 = mt.esikli_simule(vg, taban, 0.05, idx[0], idx[-1])
    assert len(n0) == len(taban) - 1 and len(n1) > 0 and len(s0) == len(s1)
    z = set(idx[[20, 40]])
    _, n2 = mt.esikli_simule(vg, taban, None, idx[0], idx[-1], zorla=z)
    assert len(n2) == 2
    kap = pd.DataFrame(np.cumprod(1 + rng.normal(0, [0.01, 0.05, 0.1], (len(idx), 3)), axis=0), index=idx, columns=list("ABC"))
    oyn = kap.pct_change().rolling(52, min_periods=26).std()
    kd = pd.DataFrame({"spek": False, "bicak": False}, index=list("ABC"))
    sec, puan = mt.dusuk_oynaklik(idx[-1], list("ABC"), oyn, kd)
    assert sec == ["A"] and puan["A"] > puan["C"]


def test_gecikme_ekle_tek_aday_ve_gecikme():
    from src import model_testi as mt
    from src import temel_test as tt

    eski = dict(tt.GECIKME)
    try:
        assert mt.gecikme_ekle(0) == mt.PEAD_TUT
        assert tt.GECIKME == eski
        assert mt.gecikme_ekle(30) == (13,)
        assert tt.GECIKME[1] == eski[1] + 30 and tt.GECIKME[4] == eski[4] + 30
    finally:
        tt.GECIKME.clear()
        tt.GECIKME.update(eski)
