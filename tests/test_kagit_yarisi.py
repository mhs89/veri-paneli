"""Kâğıt yarışı (src/kagit_yarisi.py): üç rakip aynı gün, aynı para, aynı masraf ve vergi kuralı."""
from datetime import date

import pandas as pd
import pytest

from src import kagit_yarisi as ky

GUN = pd.bdate_range("2027-01-04", "2027-01-08")   # beş işlem günü


def _fon(degerler):
    """TEFAS biçimi: D kapanışının fiyatı ertesi iş gününün tarihiyle yayımlanır."""
    return pd.Series(degerler, index=GUN + pd.offsets.BDay(1), dtype=float)


def test_uc_rakip_ayni_gunden_hesaplanir():
    t = ky.tanim()
    hisse = pd.DataFrame({"A": [1, 1.1, 1.1, 1.1, 1.2], "B": [1, 1, .9, .9, 1.0]}, index=GUN)
    v = ky.yaris([(date(2027, 1, 4), ["A", "B"])], hisse, _fon([10, 10.1, 10.2, 10.3, 11]), _fon([5, 5.5, 4.4, 5, 6]), t)
    s = {x["ad"]: x for x in v["satirlar"]}
    assert v["baslangic"] == "2027-01-04" and v["son"] == "2027-01-08" and v["gun"] == 4 and v["bos"] == 0.8
    assert s["ktv"]["getiri"] == pytest.approx(0.10 * 0.825)                       # kazançtan %17,5
    assert s["bist30"]["getiri"] == pytest.approx(0.998 * 1.2 - 1)                 # binde 2 alış masrafı, stopaj yok
    assert s["bist30"]["dusus"] == pytest.approx(4.4 / 5.5 - 1)
    p = 1 - 0.002 * 0.2                                                            # yalnız alınan %20'lik hisseye masraf
    assert s["sepet"]["getiri"] == pytest.approx(p * (0.1 * 1.2 + 0.1 * 1.0 + 0.8 * 1.0825) - 1)


def test_fon_fiyati_gelmeyen_gun_sayilmaz():
    """Son günün fon fiyatı ertesi gün yayımlanır: o gün üçünde de dışarıda, tarihler eşit kalır."""
    hisse = pd.DataFrame({"A": [1, 1, 1, 1, 2.0]}, index=GUN)
    v = ky.yaris([(date(2027, 1, 4), ["A"])], hisse, _fon([10] * 5).iloc[:4], _fon([5] * 5), ky.tanim())
    assert v["son"] == "2027-01-07" and v["satirlar"][2]["getiri"] == pytest.approx(-0.0002)
    with pytest.raises(RuntimeError):
        ky.yaris([(date(2027, 1, 8), ["A"])], hisse, _fon([10] * 5).iloc[:4], _fon([5] * 5), ky.tanim())


def test_yenilemede_yalniz_degisen_paya_masraf():
    t = {**ky.tanim(), "sepet": {"hisse_ustu": 0.5}}
    hisse = pd.DataFrame({"A": [1.0] * 5, "B": [1.0] * 5, "C": [1.0] * 5}, index=GUN)
    v = ky.sepet_serisi([(date(2027, 1, 4), ["A", "B"]), (date(2027, 1, 6), ["A", "C"])], hisse, pd.Series(1.0, index=GUN), t)
    ilk = 1 - 0.002
    assert v.iloc[0] == pytest.approx(ilk) and len(v) == 5 and v.index.is_unique
    assert v.iloc[-1] == pytest.approx(ilk - 0.002 * ilk, rel=1e-4)                # B'nin satışı + C'nin alışı


def test_temettu_eklenir_ve_ocak_dengelemesi_beklenir():
    k = pd.Series([10.0, 10, 9, 9, 9], index=GUN)
    d = ky.temettu_getirisi(pd.Series([1.0], index=[GUN[2]]), None, k)
    assert d.to_dict() == {GUN[2]: 0.1}
    kayit = [{"tarih": "2026-12-08", "hisseler": [{"kod": "X"}]}, {"tarih": "2027-01-04", "hisseler": [{"kod": "Y"}]},
             {"tarih": "2027-07-05", "mod": "sabit", "hisseler": []}]
    assert ky.donemler(kayit[:1], date(2027, 1, 4)) == []                          # eski sepet yarışa girmez
    assert ky.donemler(kayit, date(2027, 1, 4)) == [(date(2027, 1, 4), ["Y"])]


def test_pay_siniri_canli_sepetle_ayni():
    from src import birlesik_strateji as bs

    assert ky.tanim()["sepet"]["hisse_ustu"] == bs.HISSE_USTU
