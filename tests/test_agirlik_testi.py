"""Faktör ağırlık testi (src/agirlik_testi.py): takvim, ölçütler, puan, seçim kuralı ve liste."""
import numpy as np
import pandas as pd

from src import agirlik_testi as ag
from src import dogruluk as dg


def _hafta(n, bas="2019-01-04"):
    return pd.date_range(bas, periods=n, freq="W-FRI")


def test_on_kayit_var():
    assert dg.kayitli_mi(ag.TEST_ADI)


def test_karisim_agirliklari_on_kayitla_ayni():
    m1, m2 = ag.KARISIMLAR.values()
    assert m1 == {"temettu": 0.4056, "kar_yonu": 0.4056, "momentum": 0.1888}
    assert m2 == {"kar_yonu": 0.7849, "momentum": 0.2151}
    assert ag.BAS == pd.Timestamp("2019-01-01") and ag.BIT == pd.Timestamp("2025-12-31")


def test_karar_tarihleri_ceyreklik_15_sonrasi():
    idx = _hafta(110)
    t = ag.karar_tarihleri(idx, pd.Timestamp("2019-01-01"), pd.Timestamp("2020-12-31"))
    assert [(d.year, d.month) for d in t] == [(y, m) for y in (2019, 2020) for m in (1, 4, 7, 10)]
    assert all(d.day >= 15 and d.weekday() == 4 for d in t)


def test_momentum_son_ayi_atlar():
    idx = _hafta(30)
    k = pd.DataFrame({"A": np.r_[np.full(26, 100.0), [200.0, 200, 200, 200]]}, index=idx)
    m = ag.momentum_6_1(k)
    # son 4 haftadaki sıçrama 6-1 momentumuna girmez
    assert m["A"].iloc[29] == 0.0
    assert np.isnan(m["A"].iloc[20])


def _mali(net_ceyrek: list[float], oz: float = 1000.0, bas=(2017, 1)):
    """Tek çeyrek net kârlardan birikimli seri (İş Yatırım biçimi)."""
    net, ozk = {}, {}
    y, c, cum = *bas, 0.0
    for n in net_ceyrek:
        cum = n if c == 1 else cum + n
        net[f"{y}Q{c}"] = cum
        ozk[f"{y}Q{c}"] = oz
        y, c = (y, c + 1) if c < 4 else (y + 1, 1)
    return {"net": net, "ozkaynak": ozk}


def test_kar_olcutleri_surpriz_ve_roe_degisimi():
    # 12 çeyrek: kâr her yıl aynı çeyrekte biraz artıyor, son çeyrekte sıçrıyor
    q = [10, 10, 10, 10, 11, 11, 11, 11, 12, 12, 12, 30]
    v = _mali(q)
    sue, droe = ag.kar_olcutleri(v, 2019, 4)
    assert sue is not None and sue > 1.5           # son fark (30-11=19) geçmiş farklara göre büyük
    assert abs(droe - (30 - 11) / 1000) < 1e-12
    v2 = _mali([10, 10, 10, 10, 9, 9, 9, 9, 8, 8, 8, 2])
    sue2, droe2 = ag.kar_olcutleri(v2, 2019, 4)
    assert sue2 < 0 and droe2 < 0


def test_kar_olcutleri_eksik_veride_none():
    v = _mali([10, 10, 10, 10, 11])               # yalnız 5 çeyrek: tek fark var
    sue, droe = ag.kar_olcutleri(v, 2018, 1)
    assert sue is None and droe is not None
    sue, droe = ag.kar_olcutleri({"net": {}, "ozkaynak": {}}, 2019, 4)
    assert sue is None and droe is None


def test_puan_eksik_orta_sira_ve_secim():
    ev = ["A", "B", "C", "D"]
    o = {"kar_yonu": pd.Series({"A": 3.0, "B": 2.0, "C": 1.0}), "momentum": pd.Series({"A": 0.1, "B": 0.3, "C": 0.2, "D": 0.0})}
    p = ag.puanla(o, {"kar_yonu": 0.75, "momentum": 0.25}, ev)
    assert p["A"] > p["B"] > p["C"]
    assert abs(p["D"] - (0.75 * 0.5 + 0.25 * 0.25)) < 1e-12   # kâr yönü eksik -> 0,5
    assert ag.sec(p, 2) == ["A", "B"]


def test_secim_karari_on_kayit():
    assert ag.secim_karari({"M1": ("GEÇTİ", 0.30), "M2": ("GEÇTİ", 0.35)}) == "M2"
    assert ag.secim_karari({"M1": ("GEÇTİ", 0.30), "M2": ("geçmedi", 0.50)}) == "M1"
    assert ag.secim_karari({"M1": ("hedefe uygun, beceri kanıtı yok", 0.3)}) is None


def test_liste_kur_ve_tablo():
    puan = pd.Series({"A": 0.9, "B": 0.8, "X": 0.95, "Y": 0.1})
    a, b = ag.liste_kur(puan, {"A", "B"}, ["X", "Y", "A"])
    assert a == ["A", "B"] and b == ["X", "Y"]
    eski = pd.DataFrame({"kod": ["A", "Z"], "bolum": ["BIST 100", "BIST 100"], "skor": [4.0, 3.6]})
    sira = {"kar_yonu": pd.Series({"A": 0.9, "B": 0.5, "X": 1.0, "Y": 0.1}),
            "momentum": pd.Series({"A": 0.2, "B": 0.6, "X": 0.7, "Y": 0.3})}
    md = ag.liste_tablosu(eski, a, b, sira, {"kar_yonu": 0.78, "momentum": 0.22}, puan)
    assert "| BIST 100 | A | kalıyor |" in md and "| B | YENİ |" in md and "| Z | ÇIKIYOR |" in md
    assert "Kâr yönü %90" in md


def test_secimler_spekulatifi_atlar():
    t = pd.Timestamp("2019-01-18")
    olc = {"kar_yonu": pd.DataFrame({"A": [1.0], "B": [2.0], "C": [3.0]}, index=[t])}
    spek = pd.DataFrame({"A": [False], "B": [False], "C": [True]}, index=[t])
    s = ag.secimler({"kar_yonu": 1.0}, [t], {t: ["A", "B", "C"]}, olc, spek)
    assert s[t][0] == "B" and "C" not in s[t]
