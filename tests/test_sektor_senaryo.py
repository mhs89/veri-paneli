import numpy as np
import pandas as pd

from src import sektor_senaryo as ss


def _sek(hafta=300, tohum=2):
    rng = np.random.default_rng(tohum)
    idx = pd.date_range("2006-01-06", periods=hafta, freq="W-FRI")
    g = pd.DataFrame(rng.normal(0.002, 0.03, (hafta, 6)), index=idx, columns=list("ABCDEF"))
    return g


def test_olaylar_arali_ve_baslangic():
    idx = pd.date_range("2020-01-03", periods=40, freq="W-FRI")
    t = pd.Series(False, index=idx)
    t.iloc[[2, 3, 4, 8, 9, 20, 21]] = True
    assert ss.olaylar(t, ara=13) == [idx[2], idx[20]]


def test_tetikleyiciler():
    idx = pd.date_range("2020-01-03", periods=60, freq="W-FRI")
    brent = pd.Series(50.0, index=idx)
    brent.iloc[30:] = 70.0
    faiz = pd.Series(0.40, index=idx)
    faiz.iloc[40:] = 0.35
    t = ss.tetikleyiciler(brent, faiz, None, idx)
    assert t["petrol_soku"].iloc[31] and not t["petrol_soku"].iloc[50]
    assert t["faiz_indirimi"].iloc[41] and not t["faiz_artirimi"].any()
    assert "kur_sicramasi" not in t


def test_olay_testi_hedef_sektor_olay_sonrasi_kazanir():
    g = _sek()
    olay = list(g.index[20:260:20])
    for t in olay:  # A sektörü her olaydan sonraki 13 haftada güçlü
        i = g.index.get_loc(t)
        g.iloc[i + 1:i + 14, 0] += 0.02
    r = ss.olay_testi(g, olay, ["A"], 13)
    assert r["olay"] == len(olay) and r["yuzdelik"] > 0.95 and r["onde"] > 0.9
    assert ss.tuttu_mu(r, True) == "**tuttu**" and ss.tuttu_mu(r, False) == "tutmadı"
    r2 = ss.olay_testi(g, olay, ["B"], 13)
    assert r2["yuzdelik"] < 0.95
    assert ss.tuttu_mu({"olay": 3, "yuzdelik": 1, "onde": 1}, True).startswith("olay az")
    assert ss.kosulsuz(g, ["A"], 13) < r["fazla"]


def test_rotasyon_secimleri_tampon_ve_ters():
    g = _sek()
    g["A"] += 0.01
    s = ss.rotasyon_secimleri(g, 26, 13)
    assert all(len(v) == 3 for v in s.values()) and sum("A" in v for v in s.values()) > 0.8 * len(s)
    ters = ss.rotasyon_secimleri(g, 52, 13, ters=True)
    assert sum("A" in v for v in ters.values()) < 0.2 * len(ters)
    tam = ss.rotasyon_secimleri(g, 13, 4, tampon=3)
    tamsiz = ss.rotasyon_secimleri(g, 13, 4)
    degisim = lambda d: sum(len(set(a) - set(b)) for a, b in zip(list(d.values())[1:], list(d.values())[:-1]))
    assert degisim(tam) <= degisim(tamsiz)
    rng = np.random.default_rng(0)
    assert all(len(v) == 3 for v in ss.rotasyon_secimleri(g, 26, 13, rng=rng).values())


def test_zamanlama_tablosu_ve_su_an():
    g = _sek(hafta=520)
    g["A"] += 0.004
    tablo, f6 = ss.zamanlama_tablosu(g, g.index[60], g.index[-1], rastgele_adet=20)
    assert len(tablo) == 19 and "2010-2014" in tablo.columns and len(f6) == 19
    iyi = tablo[tablo["Varyant"] == "26h güç, 13h'de bir, ilk 3 dışına düşünce çık"].iloc[0]
    assert iyi["Yıllık fazla (eşit ağırlığa göre)"] > 0
    tetik = {"petrol_soku": pd.Series(True, index=g.index)}
    d = ss.su_an(g, tetik, {"petrol_soku": {"olumlu 13 hafta": {"hukum": "tutmadı"}}})
    assert d["guclu_sektorler"][0]["sektor"] == "A" and d["acik_senaryolar"][0]["olumlu"] == ["Kimya, petrol, plastik"]
    assert d["bist100_13h"] is None


def test_bist100_degisim_ayni_donem():
    idx = pd.date_range("2026-06-05", periods=30, freq="W-FRI")
    endeks = pd.Series(range(100, 130), index=idx, dtype=float)
    son = idx[-1]
    assert abs(ss.bist100_degisim(endeks, son, 13) - (129 / 116 - 1)) < 1e-12
    # sonraki haftalar sayılmaz; kısa seri ve veri yoksa None
    assert abs(ss.bist100_degisim(endeks, idx[20], 13) - (120 / 107 - 1)) < 1e-12
    assert ss.bist100_degisim(endeks.iloc[:10], son, 13) is None and ss.bist100_degisim(None, son, 13) is None
    g = _sek(hafta=30)
    assert ss.su_an(g, {}, {}, bist100=pd.Series(range(100, 130), index=g.index, dtype=float))["bist100_13h"] > 0


def test_sepetler_en_az_uc():
    g = pd.DataFrame({"X1": [0.1], "X2": [0.2], "X3": [0.3], "Y1": [0.5]})
    s = ss.sepetler(g, {"X1": "X", "X2": "X", "X3": "X", "Y1": "Y"})
    assert list(s.columns) == ["X"] and abs(s["X"].iloc[0] - 0.2) < 1e-12
