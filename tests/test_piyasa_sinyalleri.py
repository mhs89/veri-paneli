import numpy as np
import pandas as pd

from src import piyasa_sinyalleri as ps


def test_sinyaller_satirlari():
    gun = pd.bdate_range("2025-11-01", periods=300)
    k = pd.Series(10000 * np.exp(np.linspace(0, 0.3, 300)), index=gun)
    df = pd.DataFrame({"Open": k, "High": k, "Low": k, "Close": k, "Volume": 1.0})
    s = ps.sinyaller(df)
    adlar = [x["ad"] for x in s]
    assert adlar[0].startswith("EMA 20") and "EMA 20 üstte" in s[0]["deger"]
    assert "40 haftalık ortalamaya uzaklık" in adlar and "RSI 14" in adlar and "yukarı" in s[-1]["deger"]
    assert all(x["aciklama"] and x["test"] for x in s)


def test_veri_yoksa_none():
    assert ps.sinyaller(None) is None
    assert ps.sinyaller(pd.DataFrame({"Close": [1.0] * 10})) is None
