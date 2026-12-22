from datetime import date

import numpy as np
import pandas as pd
import pytest

from src import esit_agirlik as ea
from src import ileri_kayit as ik

B30 = [f"B{i:02d}" for i in range(24)]
DIGER = [f"D{i:02d}" for i in range(30)]
IDX = pd.date_range("2026-12-04", periods=70, freq="W-FRI")


def _havuz():
    return {"bist30": B30, "diger": DIGER, "sektor": {k: f"S{i % 20}" for i, k in enumerate(B30 + DIGER)}, "sektor_siniri": 2}


def _kapanis():
    rng = np.random.default_rng(1)
    r = rng.normal(0.003, 0.03, (70, 54))
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=IDX, columns=B30 + DIGER)


def test_havuz_puansiz_ve_likit_suzgeci():
    ev = pd.DataFrame({"hacim_3a_mn_usd": [5.0] * 24 + [2.0, 0.1, 3.0], "piyasa_degeri_mn_tl": [9e4] * 24 + [6000, 9e4, 100],
                       "bist100": [True] * 24 + [False] * 3, "skor": np.nan}, index=B30 + ["LIKIT", "SIG", "KUCUK"])
    h = ea.havuz_sec(ev, set(B30), {"LIKIT": "X"}, {"min_hacim_mn_usd": 1.0, "min_piyasa_degeri_mn_tl": 5000}, 2)
    assert h["bist30"] == B30 and h["diger"] == ["LIKIT"] and h["sektor"] == {"LIKIT": "X"}
    with pytest.raises(RuntimeError):
        ea.havuz_sec(ev, set(B30[:5]), {}, {}, 2)


def test_havuz_gecmis_kayda_yazilmaz(monkeypatch):
    monkeypatch.setattr(ea, "havuz", lambda: {"tarih": "x"})
    k = {"tarih": "2027-01-04"}
    assert not ea.havuz_ekle({"tarih": "2026-12-12"}, date(2026, 12, 22))
    assert ea.havuz_ekle(k, date(2027, 1, 6)) and k["esit_havuz"] == {"tarih": "x"}
    assert not ea.havuz_ekle(k, date(2027, 1, 6))      # yazılmış havuz değişmez


def test_kura_sepet_kalibi():
    h = _havuz()
    rng = np.random.default_rng(0)
    for _ in range(50):
        s = ea.kura(rng, h["bist30"], h["diger"], h["sektor"], 2)
        assert len(s) == len(set(s)) == 10 and sum(k in B30 for k in s) == 6
        assert max(pd.Series([h["sektor"][k] for k in s]).value_counts()) <= 2


def test_degerlendir_kilitli_donemlerle():
    kap = _kapanis()
    iyi = list((kap.loc["2027-04-02"] / kap.loc["2027-01-01"]).sort_values().index[-10:])
    ks = [{"tarih": "2027-01-04", "hafta": "2027-01-01", "listeler": {"Sepet": iyi}, "esit_havuz": _havuz()},
          {"tarih": "2027-04-04", "hafta": "2027-04-02", "listeler": {"Sepet": iyi}, "esit_havuz": _havuz()}]
    d = ea.degerlendir(ks[:1], kap.loc[:"2027-04-02"])
    assert d["donem"] == 1 and d["durum"] == "Ara sonuç" and d["sepet_yuzdelik"] == 1.0
    assert d["alt"] < d["getiri"] < d["ust"] < d["sepet"]
    # kuraların ortalaması havuzun kalıba göre ağırlıklı ortalamasına yakın: puansız, yansız
    r = kap.loc["2027-04-02"] / kap.loc["2027-01-01"] - 1
    assert abs(d["getiri"] - (0.6 * r[B30].mean() + 0.4 * r[DIGER].mean())) < 0.02
    assert ea.degerlendir(ks, kap)["donem"] == 2 and ea.degerlendir(ks, kap) == ea.degerlendir(ks, kap)
    assert "sepet" in ea.satir(d)


def test_kayit_ya_da_havuz_yoksa_olculmez():
    kap = _kapanis()
    assert ea.degerlendir([], kap)["durum"].startswith("Ocak 2027")
    k = {"tarih": "2027-01-04", "hafta": "2027-01-01", "listeler": {"Sepet": ["B00"]}}
    d = ea.degerlendir([k], kap)
    assert d["getiri"] is None and "havuzu" in ea.satir(d)


def test_kilitli_karar_kurallari_ayni_donemi_kullanir():
    kap = _kapanis()
    k = {"tarih": "2027-01-04", "hafta": "2027-01-01", "listeler": {}}
    don, tamam = ik.karar_donemleri([k], kap, ik._on_kayit())
    assert len(don) == 1 and not tamam and don[0][2] == kap.index[-1]
