from src import arsiv_doldur as ad


def test_ozet_kapsam():
    s = [{"kod": "A", "veri": {"_grup": "XI_29", "satis": {"2014Q1": 1, "2025Q1": 1}, "fin_gider": {"2014Q1": -1}}},
         {"kod": "B", "veri": {"_grup": "UFRS", "net": {"2025Q1": 1}}},
         {"kod": "C", "veri": {"satis": {"2025Q1": 1}}, "hata": True}]
    m = ad.ozet(s)
    assert "sanayi tablolu 2; finansman gideri satırı gelen 1" in m
    assert "finansman gideri 1 (%33)" in m and "2015 öncesi finansman gideri çeyreği: 1" in m and "Hata veren hisse: 1" in m


def test_ceyrekler_2009dan():
    q = ad.ceyrekler()
    assert q[0] == (2009, 1) and len(q) > 60
