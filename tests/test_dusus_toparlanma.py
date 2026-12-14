import pandas as pd

from src import dusus_toparlanma as dt


def test_kotu_donem_bulunur():
    ix = pd.date_range("2000-01-31", periods=80, freq="ME")
    v = [100] * 20 + [100 - i * 2 for i in range(30)] + [40 + i * 3 for i in range(30)]
    df = dt.kotu_aylar(pd.Series(v, index=ix, dtype=float))
    dn = dt.donemler(df)
    assert dn and dn[0]["ay"] >= 1
    assert len(dt.ozet(df, dn)) >= 4
