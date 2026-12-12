from datetime import date

import numpy as np
import pandas as pd

from src import ileri_kayit as ik


def _veri():
    idx = pd.date_range("2026-12-04", periods=60, freq="W-FRI")
    kap = pd.DataFrame({k: np.linspace(10, 10 * (1 + i / 10), 60) for i, k in enumerate("ABCDEFGHIJKL")}, index=idx)
    endeks = pd.Series(np.linspace(100, 120, 60), index=idx)
    tufe = pd.Series(np.linspace(1, 1.3, 60), index=idx)
    return kap, endeks, tufe


def test_ay_kayitli_ve_hafta():
    kap, _, _ = _veri()
    assert ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2026, 12, 31))
    assert not ik.ay_kayitli([{"tarih": "2026-12-10"}], date(2027, 1, 2))
    assert ik.hafta(kap.index, date(2026, 12, 10)) == pd.Timestamp("2026-12-04")
    assert ik.hafta(kap.index, date(2026, 1, 1)) is None


def test_degerlendir_ve_rapor():
    kap, endeks, tufe = _veri()
    kayit = {"tarih": "2026-12-10", "hafta": "2026-12-04", "evren": list(kap.columns),
             "listeler": {ik.LISTELER[0]: ["L", "K"], ik.LISTELER[1]: ["A"], ik.LISTELER[2]: []}}
    s = ik.degerlendir(kayit, kap, endeks, tufe, np.random.default_rng(0))
    assert len(s) == 3
    b = s[0]["bugüne kadar"]
    assert b["getiri"] > b["bist"] and b["yuzdelik"] > 0.8      # en çok yükselen iki hisse
    assert s[0]["6 ay"]["getiri"] is not None and s[0]["12 ay"]["getiri"] is not None
    assert s[2]["bugüne kadar"]["getiri"] is None               # boş liste
    metin, ozet = ik.rapor(s)
    assert ozet[-1] == "Yatırım tavsiyesi değildir." and len(ozet) <= 10 and "| 2026-12-10 |" in metin


def test_izleme_listesi_kendi_haftasindan_ve_ozet():
    kap, endeks, tufe = _veri()
    l2 = ik.LISTELER[3]
    kayit = {"tarih": "2026-12-10", "hafta": "2026-12-04", "evren": list(kap.columns),
             "listeler": {ik.LISTELER[0]: ["L", "K"], ik.LISTELER[2]: ["A"], l2: ["L"]},
             "liste_hafta": {l2: "2026-12-11"}}
    s = ik.degerlendir(kayit, kap, endeks, tufe, np.random.default_rng(0))
    assert [x["liste"] for x in s] == [ik.LISTELER[0], ik.LISTELER[2], l2]   # kayıtta olmayan liste atlanır
    oz = {o["kural"]: o for o in ik.izleme_ozeti(s, [kayit], kap, date(2027, 2, 15))}
    assert set(oz) == set(ik.IZLEME)
    assert oz[l2]["kalan_ay"] == 10 and oz[l2]["getiri"] > 0
    a, b = pd.Timestamp("2026-12-11"), kap.index[-1]
    assert abs(oz[l2]["canli_skor"] - ik.getiri(kap, ["L", "K"], a, b)) < 1e-12
    assert oz[ik.LISTELER[4]]["getiri"] is None and oz[ik.LISTELER[4]]["kalan_ay"] == 12


def test_canli_kesit_bicak_yalniz_yuksek_skorda(monkeypatch):
    from src import canli_takip as ct
    from src import tarama

    monkeypatch.setattr(tarama, "puanla", lambda ev: pd.DataFrame({"kod": ev, "skor": [4.0, 3.0, 3.8]}))
    monkeypatch.setattr(tarama, "spekulatif_mi", lambda df: pd.Series([False, False, True], index=df.index))
    sorulan = []

    def bul(kod):
        sorulan.append(kod)
        return ct.BICAK if kod == "A" else None
    monkeypatch.setattr(ct, "etiket_bulucu", lambda: (bul, {}))
    k = ik.canli_kesit(["A", "B", "C"])
    assert k["bicak"].tolist() == [True, False, False] and k["spek"].tolist() == [False, False, True]
    assert sorted(sorulan) == ["A", "C"] and tarama.ES_ZAMANLI.sayi == 1


def test_aday_hisseleri_durum_ve_sira():
    kayit = {"hafta": "2026-12-04", "listeler": {ik.LISTELER[0]: ["Z"], ik.LISTELER[2]: ["A", "B"],
                                                  ik.LISTELER[5]: ["B"]},
             "liste_hafta": {ik.LISTELER[5]: "2026-12-11"}, "skorlar": {"A": 3.1, "B": 4.2}}
    a = ik.aday_hisseleri(kayit)
    assert [x["kural"] for x in a] == [ik.LISTELER[2], ik.LISTELER[5]]
    assert a[0]["durum"] == "İzlemede" and a[1]["durum"].startswith("Elendi")
    assert [h["kod"] for h in a[0]["hisseler"]] == ["B", "A"] and a[1]["tarih"] == "2026-12-11"
