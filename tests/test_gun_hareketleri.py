from datetime import date, datetime

import pandas as pd
import pytest

from src import gun_hareketleri as gh

BUGUN = datetime(2026, 12, 21, 10, 0, tzinfo=gh.TR).timestamp()
ESKI = datetime(2026, 12, 10, 10, 0, tzinfo=gh.TR).timestamp()


def _veri(satirlar):
    return {"data": [{"s": f"BIST:{r[0]}", "d": r} for r in satirlar]}


def test_tablo_ve_uclar():
    df = gh.tablo(_veri([["AAA", 10.0, 9.98, 5e6, BUGUN], ["BBB", 20.0, 9.98, 9e6, BUGUN], ["CCC", 5.0, -4.0, 1e6, BUGUN],
                         ["DUR", 3.0, 9.0, 1e6, ESKI], ["SIF", 3.0, 0.0, 1e6, BUGUN], ["YOK", None, 3.0, 1e6, BUGUN],
                         ["HAC", 3.0, 8.0, 0, BUGUN]]))
    assert "YOK" not in df.index and abs(df.at["CCC", "degisim"] + 0.04) < 1e-12
    u = gh.uclar(df)
    assert u["gun"] == date(2026, 12, 21)
    assert list(u["yukselen"].index) == ["BBB", "AAA"]   # eşitlikte işlem tutarı; işlem görmeyen ve eski gün yok
    assert list(u["dusen"].index) == ["CCC"]


def test_eksik_yanit_kullanilmaz(monkeypatch):
    monkeypatch.setattr(gh, "ham", lambda: _veri([["AAA", 10.0, 1.0, 5e6, BUGUN]]))
    with pytest.raises(RuntimeError):
        gh.cek()
    assert gh.uclar(gh.tablo({"data": []}))["gun"] is None and isinstance(gh.tablo({}), pd.DataFrame)
