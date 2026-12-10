import numpy as np
import pandas as pd

from src import rsi_testi as rt
from src import teknik
from src import teknik_filtreler as tf


# KTLEV haftalık kapanışları (Borsa İstanbul günlük bülteni, 03.08.2026 %238 bedelsize göre düzeltilmiş),
# 06.06.2025 - 04.12.2026: 69 TL zirveden 3,69 TL'ye çöküş ve dönüş.
KTLEV = [2.16, 2.16, 2.03, 2.38, 2.38, 2.41, 2.49, 2.63, 2.79, 2.79, 2.49, 2.77, 3.26, 3.33, 3.81, 3.94, 3.93, 3.79,
         3.89, 3.85, 3.89, 4.14, 4.35, 4.49, 4.23, 4.78, 5.48, 5.28, 5.06, 5.79, 6.28, 8.4, 9.14, 10.37, 11.3, 10.68,
         11.95, 10.56, 11.89, 15.45, 16.32, 18.78, 20.33, 23.66, 23.66, 25.14, 31.05, 34.01, 34.27, 38.09, 33.8,
         37.32, 43.91, 50.98, 53.52, 50.66, 54.32, 56.19, 55.95, 45.84, 46.01, 43.58, 55.0, 63.5, 69.0, 42.68,
         37.64, 22.26, 13.16, 8.97, 8.0, 5.8, 4.07, 3.69, 4.86, 7.41, 7.43, 8.01, 10.06]


def _ktlev_gibi():
    return pd.Series(KTLEV, index=pd.date_range("2025-06-06", periods=len(KTLEV), freq="W-FRI"))


def test_klasik_rsi_coküste_asiri_satim_gostermez_yuzde_gosterir():
    k = _ktlev_gibi()
    dip = k.loc["2026-08-01":].idxmin()
    klasik, yuzde = teknik.rsi(k, olcek="fark")[dip], teknik.rsi(k, olcek="yuzde")[dip]
    assert yuzde < 20 and klasik > 30          # 19,5 ve 31,2 (uygulamada görülen)


def test_varsayilan_olcek_ve_tablo():
    assert teknik.RSI_OLCEK == "fark"            # rsi_testi 10.12.2026: klasik kaldı
    t = pd.DataFrame({"A": _ktlev_gibi(), "B": _ktlev_gibi() * 2})
    r = tf._rsi(t, olcek="yuzde")
    assert np.allclose(r["A"].dropna(), r["B"].dropna())   # yüzde RSI fiyat düzeyinden bağımsız
    assert teknik.rsi(pd.Series([5.0] * 30)).isna().all()  # hiç hareket yoksa tanımsız (100 değil)


def test_teshis_ve_karar():
    k = pd.DataFrame({"A": _ktlev_gibi()})
    tes = rt.teshis(k)
    t = tes.set_index("Ölçek")
    assert t.loc["yüzde", "Çöküşte RSI<30"] > t.loc["klasik", "Çöküşte RSI<30"]
    tablo = pd.DataFrame([
        {"Filtre": "Aşırı satım RSI<30 (klasik)", "Ufuk": "6 ay", "Ort. BIST 100 farkı": 0.05, "Enflasyonu yenen": 0.5},
        {"Filtre": "Aşırı satım RSI<30 (yüzde)", "Ufuk": "6 ay", "Ort. BIST 100 farkı": 0.04, "Enflasyonu yenen": 0.5}])
    assert rt.karar(tablo, tes)[0]
    tablo.loc[1, "Ort. BIST 100 farkı"] = 0.0
    gecti, notlar = rt.karar(tablo, tes)
    assert not gecti and "2 puandan fazla" in notlar[0]


def test_sinyaller_olcegi_geri_yukler_ve_altin():
    k = pd.DataFrame({"A": _ktlev_gibi()})
    v = pd.DataFrame({"A": 1e6}, index=k.index)
    s = rt.sinyaller(k, v, "yuzde")
    assert teknik.RSI_OLCEK == "fark" and s["Aşırı satım RSI<30 (yüzde)"]["A"].any()
    a = rt.altin_testi(pd.concat([_ktlev_gibi(), _ktlev_gibi().iloc[-1] * pd.Series(np.linspace(1, 2, 60),
                       index=pd.date_range("2025-12-05", periods=60, freq="W-FRI"))]))
    assert set(a["Ölçek"]) == {"klasik", "yüzde"} and (a["Sinyal"] >= 0).all()
