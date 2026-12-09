import numpy as np
import pandas as pd
import pytest

from src import teknik


def _sahte_veri(gun=600, egim=0.001, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=gun)
    kapanis = 100 * np.exp(np.cumsum(egim + rng.normal(0, 0.01, gun)))
    return pd.DataFrame(
        {"Open": kapanis, "High": kapanis * 1.01, "Low": kapanis * 0.99, "Close": kapanis, "Volume": 1_000_000},
        index=idx,
    )


def test_haftalik_cuma_kapanis():
    hf = teknik.haftaliga_cevir(_sahte_veri(10))
    assert all(d.weekday() == 4 for d in hf.index)


def test_rsi_sinirlar():
    r = teknik.rsi(_sahte_veri()["Close"]).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_rsi_surekli_yukselis_100():
    s = pd.Series(np.arange(1, 50, dtype=float))
    assert teknik.rsi(s).iloc[-1] == pytest.approx(100.0)


def test_atr_stop():
    assert teknik.atr_stop(100, 2, 2.5) == 95


def test_atr_stop_yuzde10_siniri():
    # ATR çok geniş olsa da stop alışın %10 altından aşağı inmez
    assert teknik.atr_stop(100, 8, 2.5) == pytest.approx(90)


def test_goreceli_guc_ayni_seri_sifir():
    s = teknik.haftaliga_cevir(_sahte_veri())["Close"]
    assert teknik.goreceli_guc(s, s).dropna().abs().max() == pytest.approx(0)


def test_ozet_ve_rejim():
    hisse = _sahte_veri(egim=0.002, seed=1)
    endeks = _sahte_veri(egim=0.0005, seed=2)
    o = teknik.ozet(hisse, endeks)
    assert o["piyasa_rejimi"] in {"yukselis", "dusus"}
    assert 0 <= o["rsi_haftalik"] <= 100
    assert o["dip_26h"] <= o["kapanis"] <= o["zirve_26h"]
