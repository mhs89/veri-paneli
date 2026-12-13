import pandas as pd

from src import dis_piyasa_oynaklik as do
from src import dogruluk as dg


def test_on_kayit_var():
    assert dg.kayitli_mi(do.TEST_ADI)


def test_karar_gunleri_ceyrek_basi():
    idx = pd.date_range("2007-12-07", "2008-07-25", freq="W-FRI")
    g = do.karar_gunleri(idx)
    assert [t.month for t in g] == [1, 4, 7] and g[0] == pd.Timestamp("2008-01-04")


def test_sec_dusuk_ve_sinif():
    o = pd.Series({f"h{i}": i / 100 for i in range(20)})
    assert do.sec_dusuk(o) == [f"h{i}" for i in range(6)]
    assert len(do.sec_dusuk(o.iloc[:10])) == 5
    assert do.sinif(0.96, True) == "CANLIYA ADAY" and do.sinif(0.96, False) == "İZLEMEDE"
    assert do.sinif(0.85, True) == "ELENDİ"
