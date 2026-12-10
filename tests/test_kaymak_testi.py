import numpy as np
import pandas as pd
import pytest

from src import kaymak_testi as kt


def _veri(n_hisse=60, hafta=520, tohum=1, kaymak_kod=None):
    rng = np.random.default_rng(tohum)
    idx = pd.date_range("2008-01-04", periods=hafta, freq="W-FRI")
    fiyatlar = {}
    for j in range(n_hisse):
        r = rng.normal(0.004, 0.05, hafta)
        k = 10 * np.exp(np.cumsum(r))
        fiyatlar[f"H{j:02d}"] = pd.DataFrame({"Open": k, "Close": k, "Volume": rng.uniform(1e5, 1e6, hafta) * (1 + j / 10),
                                              "Yayilim": 0.004}, index=idx)
    endeks = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.003, 0.03, hafta))), index=idx)
    enf = pd.Series(np.exp(np.cumsum(np.full(hafta, 0.003))), index=idx)
    sektor = {k: f"S{int(k[1:]) % 5}" for k in fiyatlar}
    return fiyatlar, endeks, enf, sektor


def test_ay_sonlari_her_ay_tek():
    idx = pd.date_range("2010-01-01", "2010-12-31", freq="W-FRI")
    a = kt.ay_sonlari(idx, "2010-01-01", "2010-12-31")
    assert len(a) == 12 and all(x.month == i + 1 for i, x in enumerate(a))


def test_fiyat_sinyalleri_gelecege_bakmaz():
    f, e, _, s = _veri()
    M = kt.matrisler(f, e.index)
    t = e.index[300]
    a = kt.fiyat_sinyalleri(M, e, s)
    f2 = {k: v.copy() for k, v in f.items()}
    for v in f2.values():
        v.loc[v.index > t, ["Close", "Open"]] *= 5
        v.loc[v.index > t, "Volume"] *= 9
    b = kt.fiyat_sinyalleri(kt.matrisler(f2, e.index), e, s)
    for ad in ("hacim", "dipten", "zirve", "sikisma", "sektor"):
        pd.testing.assert_series_equal(a[ad].loc[t], b[ad].loc[t])


def test_hacim_ve_zirve_isaretleri():
    idx = pd.date_range("2010-01-01", periods=200, freq="W-FRI")
    k = np.linspace(10, 12, 200)
    k[-1] = 20
    v = np.full(200, 1e5)
    v[-13:] = 5e5
    M = kt.matrisler({"A": pd.DataFrame({"Open": k, "Close": k, "Volume": v}, index=idx)}, idx)
    s = kt.fiyat_sinyalleri(M, pd.Series(100.0, index=idx))
    assert s["hacim"]["A"].iloc[-1] and not s["hacim"]["A"].iloc[-30]
    assert s["zirve"]["A"].iloc[-1]


def test_evren_cikanlari_ve_kisa_gecmisi_almaz():
    f, e, _, _ = _veri(n_hisse=10)
    M = kt.matrisler(f, e.index)
    M["K"].loc[: e.index[200], "H00"] = np.nan    # kısa geçmiş
    t = e.index[230]
    ev = kt.evren_sec(M["K"], M["T"], t, n=5, cikislar={"H09": e.index[100]})
    assert "H00" not in ev and "H09" not in ev and len(ev) == 5
    beklenen = M["T"].loc[:t].tail(26).mean().drop(["H00", "H09"]).sort_values(ascending=False).index[0]
    assert ev[0] == beklenen  # en yüksek işlem tutarı


def test_profil_ayirt_ve_kat():
    t = pd.Timestamp("2010-01-29")
    rows = []
    # 100 gözlem: 10 kaymak (8'inde sinyal), 30 kaybeden (8'inde sinyal), 60 diğer (14'ünde sinyal)
    for i in range(100):
        kaymak, kaybeden = i < 10, 10 <= i < 40
        sig = (i < 8) or (10 <= i < 18) or (40 <= i < 54)
        rows.append({"tarih": t, "kod": f"K{i}", "s": sig, "kaymak": kaymak, "kaybeden": kaybeden,
                     "kat12": 2.5 if kaymak else (0.5 if kaybeden else 1.0)})
    p = kt.profil_satiri(pd.DataFrame(rows), "s")
    assert p["taban"] == pytest.approx(0.10)
    assert p["kazananda"] == pytest.approx(0.8)
    assert p["kaybedende"] == pytest.approx(8 / 30)
    assert p["ayirt"] == pytest.approx(3.0)
    assert p["sinyalde_kaymak"] == pytest.approx(8 / 30)
    assert p["kat"] == pytest.approx((8 / 30) / 0.10)


def test_umut_verici_tum_kosullar():
    iyi = {"kat": 2, "ayirt": 2, "yil_tutarlilik": 0.8, "yarilar": {"2006-2015": 1.5, "2016-2024": 1.3}, "aylik_sinyal": 8}
    assert kt.umut_verici(iyi)
    assert not kt.umut_verici({**iyi, "ayirt": 1.1})        # kaybedenlerde de aynı sıklıkta
    assert not kt.umut_verici({**iyi, "yarilar": {"2006-2015": 1.5, "2016-2024": 1.0}})
    assert not kt.umut_verici({**iyi, "aylik_sinyal": 2})


def test_son6_herhangi_bir_ay():
    t = pd.date_range("2010-01-31", periods=10, freq="ME")
    d = pd.DataFrame({"tarih": list(t), "kod": "A", "likit_sira": 1, "x": [True] + [False] * 9})
    out = kt.son6_ekle(d, ["x"])
    assert out["x_6a"].tolist() == [True] * 6 + [False] * 4


def test_rastgele_k_ayni_sayida():
    ev = {pd.Timestamp("2010-01-01") + pd.Timedelta(weeks=i): np.arange(50) / 100 for i in range(20)}
    en_iyi = {t: [0.49, 0.48] for t in ev}
    r = kt.rastgele_k(en_iyi, ev, adet=200)
    assert r["gecti"] and r["yuzdelik"] == 1.0
    kotu = {t: [0.0, 0.01] for t in ev}
    assert kt.rastgele_k(kotu, ev, adet=200)["yuzdelik"] == 0.0


def test_cikis_haftasi_kurallari():
    yol = np.linspace(1, 2, 53)          # 52 haftada %100
    enf = np.linspace(1, 1.3, 53)
    end = np.linspace(1, 1.2, 53)
    assert kt.cikis_haftasi("E12", yol, enf, end) == 52
    assert kt.cikis_haftasi("E6", yol, enf, end) == 26
    w = kt.cikis_haftasi("Ea", yol, enf, end)
    assert w % 4 == 0 and (yol[w] - 1) >= (enf[w] - 1) + 0.20 and (yol[w - 4] - 1) < (enf[w - 4] - 1) + 0.20
    # bilanço güçlü: Ea koşulu tutsa da tut
    assert kt.cikis_haftasi("Eb", yol, enf, end, guclu=[True] * 53) == 52
    assert kt.cikis_haftasi("Eb", yol, enf, end, guclu=[None] * 53) == w
    # zararda iken ilgi sönmesi çıkış değildir (stop yok)
    kotu = np.linspace(1, 0.8, 53)
    assert kt.cikis_haftasi("Ec", kotu, enf, end, np.ones(53, bool), np.ones(53, bool)) == 52
    assert kt.cikis_haftasi("Ec", yol, enf, end, np.ones(53, bool), np.ones(53, bool)) < 52


def test_pozisyon_yolu_borsadan_cikis():
    idx = pd.date_range("2010-01-01", periods=80, freq="W-FRI")
    k = np.full(80, 10.0)
    k[40:] = np.nan
    M = kt.matrisler({"A": pd.DataFrame({"Open": k, "Close": k, "Volume": 1.0}, index=idx)}, idx)
    y = kt.pozisyon_yolu(M, "A", 5, {"A": idx[39]})
    assert y[0] == 1.0 and y[10] == pytest.approx(1.0) and y[-1] == pytest.approx(0.7)


def test_kalan_fon_yoksa_tufe():
    idx = pd.date_range("2010-01-01", periods=60, freq="W-FRI")
    enf = pd.Series(np.linspace(1, 1.5, 60), index=idx)
    nakit = pd.Series(np.linspace(1, 2, 30), index=idx[30:])
    assert kt.kalan_fon(nakit, enf, idx[0], idx[10]) == pytest.approx(enf.iloc[10] / enf.iloc[0])
    assert kt.kalan_fon(nakit, enf, idx[35], idx[50]) == pytest.approx(nakit.iloc[20] / nakit.iloc[5])


def test_uctan_uca_rastgele_veride_yanlilik_yok():
    f, e, enf, s = _veri(n_hisse=60, hafta=520)
    sonuc = kt.calistir(f, e, enf, None, s, {}, {}, e.index[-1], adet=100, kaydet=False)
    assert sonuc["kesit"] > 50
    yuzde = [t[u]["yuzdelik"] for t in sonuc["ticaret"].values() for u in ("6 ay", "12 ay") if t.get(u)]
    assert yuzde and 0.15 < float(np.mean(yuzde)) < 0.85     # rastgele veride beceri görünmemeli
    k = sonuc["cikis"]["kurallar"]
    assert ("E12", "fon") in k and ("Ea", "fon") in k and ("Eb", "fon") not in k  # bilanço yok
    metin = kt.rapor({**sonuc, "kilit": "kilit", "izleme": 0, "bugun": None})
    assert "Kaymağı" in metin and "Rastgele girişler" in metin


def test_kaydirmali_kiyas_ortusmeyi_hesaba_katar():
    tarihler = pd.date_range("2006-01-31", periods=120, freq="ME")
    ev = {t: np.arange(40) / 100 for t in tarihler}
    iyi = {t: [0.39, 0.38, 0.37] for t in tarihler}
    r = kt.kaydirmali_kiyas(iyi, ev, 12, adet=100)
    assert r["gecti"] and r["kayis"] == 12 and r["donem"] == 10
    assert kt.kaydirmali_kiyas({t: [0.0] for t in tarihler[:3]}, ev, 12, adet=50) is None   # kayış başına <5 dönem
