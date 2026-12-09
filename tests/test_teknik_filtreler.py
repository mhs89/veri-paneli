

def test_tepe_asiri_uzamis_hisseyi_isaretler():
    import numpy as np
    import pandas as pd
    from src import teknik_filtreler as tf
    idx = pd.date_range("2020-01-03", periods=80, freq="W-FRI")
    duz = pd.Series(100.0, index=idx)
    roket = pd.Series(np.r_[np.full(60, 100.0), 100 * 1.04 ** np.arange(1, 21)], index=idx)
    k = pd.DataFrame({"DUZ": duz, "ROKET": roket})
    t = tf.tepe(k)
    assert not t["DUZ"].any()
    assert t["ROKET"].iloc[-1]
    assert not t["ROKET"].iloc[:60].any()
    o = tf.tepe_olcutleri(k, pd.DataFrame(1.0, index=idx, columns=k.columns))
    assert set(o) == set(tf.TEPE_OLCUTLERI)
