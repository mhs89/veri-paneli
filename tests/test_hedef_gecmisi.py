from datetime import date

import pandas as pd

from src import hedef_gecmisi as hg


def test_kaydet_ve_yon(tmp_path):
    yol = tmp_path / "h.csv"
    hg.kaydet(pd.DataFrame([{"kod": "AAA", "hedef_ort": 100.0}, {"kod": "BBB", "hedef_isy": 50.0},
                            {"kod": "CCC"}]), date(2026, 11, 1), yol)
    hg.kaydet(pd.DataFrame([{"kod": "AAA", "hedef_ort": 110.0}, {"kod": "BBB", "hedef_isy": 50.5}]), date(2026, 12, 5), yol)
    hg.kaydet(pd.DataFrame([{"kod": "AAA", "hedef_ort": 111.0}]), date(2026, 12, 5), yol)  # aynı gün: yenisi geçerli
    g = hg.oku(yol)
    assert len(g) == 4 and "CCC" not in set(g["kod"])          # hedefi olmayan satır yazılmaz
    assert hg.yon("AAA", gecmis=g) == 1
    assert hg.yon("BBB", gecmis=g) == 0                         # %1 değişim eşiğin altında
    assert hg.yon("AAA", gun=60, gecmis=g) is None              # 60 gün önce kayıt yok
    assert hg.yon("ZZZ", gecmis=g) is None
