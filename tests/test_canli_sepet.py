"""Bugünkü sepet kuralının ölçümü: seçim zinciri, %10 tavan, rastgele sepetlerin aynı kurala uyması, KAP paketleme (ağsız)."""
import numpy as np
import pandas as pd

from src import canli_sepet_testi as cs


def _k(n=60):
    d = pd.DataFrame({"skor": np.linspace(4.4, 2.0, n), "on_skor": np.linspace(9, 3, n), "deger_tuzagi": False, "goreceli_guc_26h": 0.1,
                      "bicak": False, "likit30": [i % 2 == 0 for i in range(n)], "on_filtre": True}, index=[f"H{i:02d}" for i in range(n)])
    return d


def test_liste_zinciri():
    d = _k()
    d.loc["H00", "bicak"] = True
    d.loc["H01", "on_skor"] = 0                                   # ilk 40 adaya giremez
    d.loc["H02", ["goreceli_guc_26h", "deger_tuzagi"]] = [1.5, True]   # spekülatif
    s = cs.liste(d)
    assert not {"H00", "H01", "H02"} & set(s.index) and (s >= 3.5).all() and len(s) <= cs.LISTE and s.is_monotonic_decreasing


def test_sepet_tavan_ve_sektor():
    d = _k()
    d["skor"] = [4.0 - i / 100 if i < 7 else 3.0 for i in range(60)]
    x = cs.sepet(d, {f"H{i:02d}": "A" if i < 4 else f"S{i}" for i in range(60)}, 2)
    assert set(x) == {"H00", "H01", "H04", "H05", "H06"} and set(x.values()) == {0.10}      # 5 hisse: %50 fonda kalır
    assert cs.sepet(d.assign(skor=3.0), {}, 2) == {}


def test_rastgele_ayni_yapi():
    d = _k()
    sek = {k: f"S{i % 5}" for i, k in enumerate(d.index)}
    x = cs.sepet(d, sek, 2)
    rng = np.random.default_rng(0)
    for y in (cs.rastgele_sepet(x, d, rng), cs.sektorlu_sepet(x, d, sek, rng)):
        assert len(y) == len(x) and set(y.values()) == set(x.values()) and set(y) <= set(cs.havuz(d))
    y = cs.rastgele_sepet(x, d, rng)
    assert sum(d.at[k, "likit30"] for k in y) == sum(d.at[k, "likit30"] for k in x)
    z = cs.sektorlu_sepet(x, d, sek, rng)
    assert sorted(sek[k] for k in z) == sorted(sek[k] for k in x)
    assert cs.rastgele_sepet({}, d, rng) == {}


def _rapor(bitis, ay, net, oz):
    return {"bicim": "genel", "nitelik": "Konsolide", "baslangic": bitis[:4] + "-01-01", "bitis": bitis, "ay": ay, "kum": {"net": net}, "kum0": {"net": net / 2},
            "bil": {"ozkaynak": oz, "ozkaynak_toplam": oz}, "bil0": {"ozkaynak": oz, "ozkaynak_toplam": oz}, "bil0_tarih": f"{int(bitis[:4]) - 1}-12-31"}


class _V:
    def __init__(self, r):
        self.r = r

    def rapor(self, k, q):
        return self.r.get(q)

    def _kat(self, k, q, r):
        return 1.0


def test_paket_ve_oranlar():
    c = cs.Canli.__new__(cs.Canli)
    c.v = _V({(2019, 3): _rapor("2019-09-30", 9, 30.0, 200.0), (2018, 4): _rapor("2018-12-31", 12, 20.0, 180.0), (2018, 3): _rapor("2018-09-30", 9, 15.0, 160.0)})
    r, n = c.paketle("X", (2019, 3))
    assert n                                                    # 2023 sonundan önce bütün rakamlar kendi TL'sinde
    h = cs.kd.hesapla(r, 700.0, "Holding", nominal=n)
    assert h["net_soy"] == 30 + 20 - 15 and h["fk"] == 20 and h["pddd"] == 3.5 and abs(h["roe"] - 35 / 180) < 1e-4
    c.v.r[(2018, 4)]["bitis"] = "2018-11-30"                    # yıl sonu raporu son raporun önceki dönemine bağlanmıyor
    assert c.paketle("X", (2019, 3))[0]["yil"] is None
