from datetime import date

import numpy as np
import pandas as pd

from src import zaman_yolculugu as zy


def test_aciklanmis_son_ceyrek():
    assert zy.aciklanmis_son_ceyrek(date(2026, 6, 8)) == (2025, 4)     # Q1 + 75 gün = 14 Haziran → henüz değil
    assert zy.aciklanmis_son_ceyrek(date(2025, 12, 8)) == (2025, 2)    # Q3 + 75 gün = 14 Aralık → henüz değil
    assert zy.aciklanmis_son_ceyrek(date(2025, 12, 20)) == (2025, 3)
    assert zy.aciklanmis_son_ceyrek(date(2026, 4, 15)) == (2025, 4)


def test_ttm():
    b = {"2025Q1": 10, "2025Q4": 50, "2026Q1": 20}
    assert zy.ttm(b, 2026, 1) == 60
    assert zy.ttm(b, 2025, 4) == 50
    assert zy.ttm({"2026Q2": 30}, 2026, 2) == 60  # yedek: yıllıklaştırma


def test_skorla_ucuz_kaliteli_one_cikar():
    df = pd.DataFrame({"fk": [5, 30, -2], "pddd": [0.8, 4, 1], "roe": [0.3, 0.05, -0.1],
                       "gg26": [0.1, 0.1, 0.1], "ort_ustu": [True, True, True], "oynaklik": [0.3, 0.3, 0.3]},
                      index=["IYI", "PAHALI", "ZARAR"])
    s = zy.skorla(df, {})
    assert s["IYI"] > s["PAHALI"] and s["IYI"] > s["ZARAR"]


def test_calistir_uctan_uca():
    idx = pd.bdate_range("2023-01-02", "2026-12-07")
    rng = np.random.default_rng(1)
    gunluk = {}
    for i in range(15):
        c = pd.Series(10 * np.exp(np.cumsum(rng.normal(0.001, 0.02, len(idx)))), idx)
        gunluk[f"H{i}"] = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1000.0 * (i + 1)})
    endeks = pd.Series(np.linspace(100, 200, len(idx)), idx)
    temel = {k: {"net_kar": {"2025Q4": 100.0 + i, "2026Q1": 30.0, "2025Q1": 20.0, "2025Q3": 70.0, "2024Q4": 90.0, "2024Q3": 60.0},
                 "ozkaynak": {"2026Q1": 1000.0, "2025Q3": 900.0}} for i, k in enumerate(gunluk)}
    pay = {k: 100.0 for k in gunluk}
    t = [pd.Timestamp("2025-12-08"), pd.Timestamp("2026-06-08")]
    b = zy.calistir(t, gunluk, endeks, pay, temel, {}, {"BIST 100": endeks})
    assert len(b) == 2 and len(b[0][2]) == 10
    metin = zy.rapor(b)
    assert "Rastgele" in metin and "BIST 100" in metin and "2025Q2" in metin
    assert "Uyarı:** bu tarihte" in metin   # 2025Q2 için bilanço verisi yok: kullanıcı uyarılmalı
