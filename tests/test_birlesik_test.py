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


def test_kapili_hedefler_kapi_kapaliyken_fonda_bekler_acilinca_kurar():
    import pandas as pd
    from src import birlesik_test as bt
    idx = pd.date_range("2024-01-05", periods=30, freq="W-FRI")
    t0, t1 = idx[0], idx[26]
    h = {"altin": 0.2, "fon": 0.4, "A": 0.2, "B": 0.2}
    kapi = pd.Series(False, index=idx)
    kapi.iloc[5:] = True
    sonuc = bt.kapili_hedefler({t0: h, t1: h}, kapi, idx)
    assert sonuc[t0] == {"altin": 0.2, "fon": 0.8}
    assert sonuc[idx[5]] == h            # kapının açıldığı ilk hafta hedef kurulur
    assert sonuc[t1] == h and len(sonuc) == 3


def test_kapi_karari():
    from src import birlesik_test as bt
    a = {"Yıllık getiri": 0.30, "6 ayda enflasyonu %5+ yendiği dönem": 0.6, "12 ayda enflasyonu %10+ yendiği yıl": 0.5}
    assert bt.kapi_karari(a, dict(a))[0]
    assert not bt.kapi_karari(a, {**a, "Yıllık getiri": 0.29})[0]
