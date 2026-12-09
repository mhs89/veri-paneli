import numpy as np
import pandas as pd

from src import birlesik_test as bt


def test_rejim_esikleri():
    assert bt.rejim(-0.1) == "eksi"
    assert bt.rejim(0.02) == "normal"
    assert bt.rejim(0.08) == "yuksek"
    assert bt.rejim(float("nan")) == "normal"


def test_hisse_sec_6_bist30_4_diger():
    puan = pd.Series({f"A{i}": 1 - i / 100 for i in range(10)} | {f"B{i}": 0.5 - i / 100 for i in range(10)})
    s = bt.hisse_sec(puan, {f"B{i}" for i in range(10)})
    assert len(s) == 10 and sum(k.startswith("B") for k in s) == 6


def test_puanla_eksik_orta():
    p = bt.puanla(["X", "Y"], pd.Series({"X": 0.5, "Y": 0.1}), pd.Series(dtype=float), pd.Series(dtype=float))
    assert p["X"] > p["Y"]


def test_simule_kayma_ve_dengeleme():
    idx = pd.date_range("2020-01-03", periods=4, freq="W-FRI")
    g = pd.DataFrame({"A": [0, 1.0, 0, 0], "fon": 0.0}, index=idx)
    v = bt.simule(g, {idx[0]: {"A": 0.5, "fon": 0.5}})
    assert abs(v.iloc[-1] - 1.5 * (1 - bt.MALIYET / 2)) < 1e-9
