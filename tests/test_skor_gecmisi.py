from datetime import date

import pandas as pd

from src import getiri, skor_gecmisi as sg


def test_kaydet_ve_ortalama(tmp_path):
    yol = tmp_path / "s.csv"
    for i, (t, s) in enumerate([("2026-11-10", 4.0), ("2026-11-17", 3.0), ("2026-11-24", 4.0), ("2026-12-01", 3.0)]):
        sg.kaydet(pd.DataFrame({"kod": ["X", "Y"], "skor": [s, None]}), date.fromisoformat(t), yol)
    sg.kaydet(pd.DataFrame({"kod": ["X"], "skor": [3.5]}), date(2026, 12, 1), yol)   # aynı gün: yenisi geçerli
    g = sg.oku(yol)
    assert len(g) == 4 and "Y" not in set(g["kod"])
    assert sg.ortalama("X", gecmis=g) == round((4 + 3 + 4 + 3.5) / 4, 2)
    assert sg.ortalama("X", guncel=5.0, gecmis=g) == round((3 + 4 + 3.5 + 5) / 4, 2)
    assert sg.ortalama("Z", guncel=2.0, gecmis=g) == 2.0 and sg.ortalama("Z", gecmis=g) is None


def test_donem_enflasyonu():
    a = pd.Series([0.02, 0.03], [pd.Timestamp("2026-10-01"), pd.Timestamp("2026-11-01")])
    assert abs(getiri.donem_enflasyonu(date(2026, 10, 1), date(2026, 12, 1), 0.30, a) - (1.02 * 1.03 - 1)) < 1e-12
    # Açıklanmamış ay (Aralık) tahminle
    r = getiri.donem_enflasyonu(date(2026, 11, 1), date(2027, 1, 1), 0.30, a)
    assert abs(r - (1.03 * 1.30 ** (1 / 12) - 1)) < 1e-9
    assert getiri.donem_enflasyonu(date(2026, 11, 1), date(2026, 12, 1), None, None) is None
