"""Giriş yolları karşılaştırması: kurallar uydurma veriyle (dal claude/giris-yollari)."""
import numpy as np
import pandas as pd
import pytest

from src import giris_yollari as gy
from src import giris_yollari_veri as gv

T = pd.Timestamp


def _o(p, tufe=0.30, fonlama=None):
    gun = pd.bdate_range("2020-01-01", "2023-12-29")
    hep = pd.date_range("2019-01-01", "2023-12-31")
    p = pd.Series({T(k): x for k, x in p.items()})
    pg = p.reindex(p.index.union(hep)).ffill().reindex(hep)
    aylar = pd.date_range("2018-12-01", "2023-11-01", freq="MS")
    yil = pd.Series(tufe, index=aylar) if np.isscalar(tufe) else tufe
    d = p.diff()
    n = (gun - gun[0]).days.to_numpy()
    return {"gun": gun, "fon": pd.Series(np.exp(0.001 * n) * (1 + 0.1 * np.sin(n / 60)), gun), "faiz": pd.Series(np.exp(0.0006 * n), gun),
            "duzey": pd.Series(np.exp(0.0005 * n), gun), "politika": p, "fonlama": pg if fonlama is None else fonlama, "tufe": yil,
            "artis": d[d > 0].index, "indirim": d[d < 0].index, "reel": pg - 0.30}


def test_aylik_alim_artista_durur_ve_isaretler_ertesi_gun():
    o = _o({"2019-01-01": 0.36, "2020-03-19": 0.35, "2020-04-20": 0.40})
    x = gy.pencere(o, T("2020-01-01"), denetle=True)
    a = x["al"]["A"]
    assert [t for _, t in a[:6]] == [T("2020-01-01"), T("2020-02-03"), T("2020-03-02"), T("2020-04-01"), None, None]
    assert x["al"]["isaret"][0] == T("2020-03-20")      # indirim 19 Mart, alım ertesi işlem günü
    assert x["al"]["isaret"][1] is None                 # ikinci indirim yok
    assert x["hissede"]["A"] == pytest.approx(0.6) and x["hissede"]["B"] == pytest.approx(0.25)


def test_fonlama_donmediyse_ilk_isaret_gelmez():
    hep = pd.date_range("2019-01-01", "2023-12-31")
    o = _o({"2019-01-01": 0.36, "2020-03-19": 0.35}, fonlama=pd.Series(0.39, hep))
    assert gy.pencere(o, T("2020-01-01"))["al"]["isaret"] == [None, None, None]


def test_reel_faiz_isareti_enflasyon_aciklaninca():
    aylar = pd.date_range("2018-12-01", "2023-11-01", freq="MS")
    yil = pd.Series(0.30, aylar)
    yil[aylar >= "2020-05-01"] = 0.32                   # Mayıs enflasyonu 3 Haziran'da bilinir: 36 - 32 = 4
    x = gy.pencere(_o({"2019-01-01": 0.36}, tufe=yil), T("2020-01-01"))
    assert x["al"]["isaret"][2] == T("2020-06-04")


def test_yol_hepsi_faizde_ve_hepsi_fonda():
    o = _o({"2019-01-01": 0.36})
    f, r = o["fon"], o["faiz"]
    assert gy.yol([(1.0, None)], f, r).iloc[-1] == pytest.approx(r.iloc[-1] / r.iloc[0])
    s = gy.yol([(1.0, f.index[0])], f, r)
    assert s.iloc[0] == pytest.approx(0.996) and s.iloc[-1] == pytest.approx(0.996 * f.iloc[-1] / f.iloc[0])
    p = [(0.4, f.index[10]), (0.6, f.index[500])]
    assert gy.defter(p, f, r) == pytest.approx(gy.yol(p, f, r).iloc[-1])


def test_donemler_bekleme_bolmez_artis_bitirir():
    p = pd.Series({T("2006-01-01"): 10, T("2007-01-01"): 12, T("2008-01-01"): 11, T("2009-12-01"): 10, T("2010-01-01"): 13, T("2011-01-01"): 12.0})
    assert gv.donemler(p) == [(T("2008-01-01"), T("2010-01-01")), (T("2011-01-01"), None)]


def test_karar_dortte_uc():
    assert gy.ustun([1.1, 1.1, 1.1, 0.9]) == "önde"
    assert gy.ustun([1.1, 1.1, 0.9, 0.9]) == "belirsiz"
    assert gy.ustun([1.01, 1.01, 1.01, 0.5]) == "belirsiz"     # sık önde ama ortalaması geride
    assert gy.ustun([0.9, 0.9, 0.9, 1.05]) == "geride"


def test_olc_gerilik():
    g = pd.bdate_range("2020-01-01", periods=4)
    m = gy.olc(pd.Series([1, 0.9, 1.0, 1.3], g), pd.Series([1, 1.0, 1.1, 1.2], g), pd.Series([1, 1, 1, 1.1], g))
    assert m["geride"] == 0.5 and m["dusus"] == pytest.approx(-0.1) and m["reel"] == pytest.approx(130 / 1.1)
