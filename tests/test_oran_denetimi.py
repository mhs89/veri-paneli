from datetime import date

import pandas as pd

from src import oran_denetimi as od


def test_eski_ceyrek_ve_neden():
    df = pd.DataFrame({"son_ceyrek": ["2026Q3", "2026Q2"], "finans_turu": [None, "banka"], "fk": [5, 2.3],
                       "fk_isy": [5, 2.3], "fk_yahoo": [5, 1.8], "fark_fk_isy": [0, 0], "fark_fk_yahoo": [0, 0.25]},
                      index=["A", "ALBRK"])
    s = "\n".join(od.ozet(df, date(2026, 12, 14)))
    assert "Eski kalan 1: ALBRK" in s and "grubun tamamı eski" in s
