from datetime import date

import pandas as pd

from src import birlesik_strateji as bs, evds


def test_elektrik_nabzi():
    gun = pd.date_range("2025-01-01", "2026-12-10", freq="D")
    s = pd.Series(100.0, index=gun)
    s[s.index >= "2026-11-13"] = 105.0
    n = evds.elektrik_nabzi(pd.DataFrame({"elektrik_tuketim": s}))
    assert abs(n["degisim"] - 0.05) < 1e-9 and n["son"] == pd.Timestamp("2026-12-10")
    assert evds.elektrik_nabzi(pd.DataFrame({"elektrik_tuketim": s[-40:]})) is None
    assert evds.elektrik_nabzi(None) is None


def test_hedef_basligi_ve_sonraki_dengeleme():
    g = {"hisse": 0.4, "altin": 0.2, "fon": 0.4}
    assert bs.hedef_basligi(g, date(2026, 12, 14)) == "Hedef: %40 hisse, %20 altın, %40 fon · sonraki dengeleme Ocak"
    assert bs.sonraki_dengeleme(date(2027, 3, 2)) == date(2027, 7, 1)
    assert bs.sonraki_dengeleme(date(2027, 7, 9)) == date(2027, 7, 1)
