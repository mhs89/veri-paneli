import numpy as np
import pandas as pd

from src import dagilim_testi as dt


def _veri():
    idx = pd.date_range("2018-01-05", "2026-11-27", freq="W-FRI")
    n = len(idx)
    hisse = pd.Series(100 * np.exp(np.cumsum(np.r_[np.full(n // 2, 0.01), np.full(n - n // 2, -0.005)])), idx)
    altin = pd.Series(np.linspace(100, 400, n), idx)
    dolar = pd.Series(np.linspace(5, 50, n), idx)
    fon = pd.Series(np.linspace(1, 4, n), idx)
    faiz = pd.Series([24.0] * (n // 2) + [40.0] * (n - n // 2), idx)
    tufe = pd.Series(np.linspace(0.2, 0.6, 108), pd.date_range("2018-01-01", periods=108, freq="MS"))
    return idx, hisse, altin, dolar, fon, faiz, tufe


def test_sinyaller_ve_karar():
    idx, hisse, altin, dolar, fon, faiz, tufe = _veri()
    s = dt.sinyaller(hisse, faiz, tufe, dolar, [pd.Timestamp("2023-05-14")])
    assert s["trend"].iloc[100] and not s["trend"].iloc[-1]
    assert not s.loc["2023-05-05", "secim"] and s.loc["2023-06-30", "secim"]
    assert not s["enflasyon"].iloc[-1]               # enflasyon yükseliyor
    p = dt.giris_puani(s)
    assert dt.karar(1.0) == "giriş uygun" and dt.karar(0.5) == "kademeli gir" and dt.karar(0.2) == "bekle"
    assert dt.karar(p.iloc[-1]) == "kademeli gir"     # trend ve enflasyon olumsuz, faiz/kur/seçim olumlu: 3/5
    assert "Kademeli gir" in dt.bugunku_durum(s) and "❌" in dt.bugunku_durum(s)


def test_stratejiler_ve_rapor():
    idx, hisse, altin, dolar, fon, faiz, tufe = _veri()
    fiyat = pd.DataFrame({"hisse": hisse, "altin": altin, "dolar": dolar, "fon": fon})
    s = dt.sinyaller(hisse, faiz, tufe, dolar, [])
    w = dt.agirliklar(s, altin)
    assert len(w) == 6 and all(abs(a.sum(axis=1) - 1).max() < 1e-9 for a in w.values())
    g = fiyat.pct_change()
    deg = {ad: dt.simule(a, g[g.index >= "2020-01-01"]) for ad, a in w.items()}
    assert abs(deg["Hep katılım fonu"].iloc[-1] - fon.iloc[-1] / fon[fon.index < "2020-01-01"].iloc[-1]) < 0.02
    tufe_h = (1 + tufe / 12).cumprod().resample("W-FRI").last().ffill()
    oz = pd.DataFrame([{"Strateji": a, **dt.ozet(d, tufe_h)} for a, d in deg.items()])
    don = dt.donemler(deg, tufe_h, pd.Timestamp("2020-01-01"), idx[-1])
    assert len(don) >= 12 and "TÜFE" in don
    sig = dt.sinyal_testi(s, hisse)
    m = dt.rapor(s, oz, oz, don, sig, "fon")
    assert "Bugünkü durum" in m and "6 aylık dönem" in m and "Giriş puanı" in m


def test_teyitler_ve_karar():
    idx, hisse, altin, dolar, fon, faiz, tufe = _veri()
    hacim = pd.Series(np.r_[np.full(len(idx) - 20, 100.0), np.full(20, 50.0)], idx)   # son haftalarda hacim düşük
    akis = pd.Series(np.r_[np.full(len(idx) - 6, 1.0), np.full(6, -5.0)], idx)       # son haftalarda fon çıkışı
    s = dt.sinyaller(hisse, faiz, tufe, dolar, [], hacim, akis)
    assert not s["hacim_teyit"].iloc[-1] and not s["fon_teyit"].iloc[-1] and s["fon_teyit"].iloc[50]
    son = s.iloc[-1]
    assert dt.karar_teyitli(0.9, son, []) == "giriş uygun"
    assert dt.karar_teyitli(0.9, son, ["hacim_teyit"]) == "kademeli gir"
    assert dt.karar_teyitli(0.9, pd.Series({"hacim_teyit": np.nan}), ["hacim_teyit"]) == "giriş uygun"
    w = dt.agirliklar(s, altin)
    assert "Giriş puanı + iki teyit" in w and len(w) == 9
    oz = pd.DataFrame([{"Strateji": "Giriş puanı: uygun / kademeli / bekle", "Yıllık getiri": 0.30, "En büyük düşüş": -0.30},
                       {"Strateji": "Giriş puanı + hacim teyidi", "Yıllık getiri": 0.32, "En büyük düşüş": -0.25},
                       {"Strateji": "Giriş puanı + fon akışı teyidi", "Yıllık getiri": 0.20, "En büyük düşüş": -0.25}])
    don = pd.DataFrame({"Giriş puanı: uygun / kademeli / bekle": [0.1, 0.1, 0.1],
                        "Giriş puanı + hacim teyidi": [0.12, 0.1, 0.09], "Giriş puanı + fon akışı teyidi": [0.05, 0.1, 0.1]})
    k = dt.teyit_karari(oz, don)
    assert k["hacim_teyit"]["kullan"] and not k["fon_teyit"]["kullan"]
    d = dt.bugunku_durum(s, k)
    assert "Kademeli gir" in d or "Bekle" in d
    assert "karara katılmıyor" in d and "KULLANILIYOR" in dt.teyit_md(k)
