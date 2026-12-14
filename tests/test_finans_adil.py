import pandas as pd

from src import adil_aralik as aa
from src import finans_adil as fa


def _evren():
    s = {}
    for i, (p, r, fk) in enumerate([(1.5, 0.26, 5.8), (1.2, 0.20, 6.0), (0.9, 0.15, 6.0), (1.8, 0.30, 6.0),
                                     (1.0, 0.18, 5.5), (2.0, 0.35, 5.7)]):
        s[f"BNK{i}"] = dict(sektor="Banka", pddd=p, roe=r, fk=fk, piyasa_degeri_mn_tl=1e5, hacim_3a_mn_usd=50)
    s["SGR"] = dict(sektor="Sigorta", pddd=2.0, roe=0.35, fk=5.7, piyasa_degeri_mn_tl=5e4, hacim_3a_mn_usd=10)
    s["FKT"] = dict(sektor="Finansal kiralama/faktoring", pddd=0.6, roe=0.25, fk=2.4, piyasa_degeri_mn_tl=500,
                    hacim_3a_mn_usd=0.1)   # likit değil: havuza girmez
    # KTLEV benzeri: tek seferlik kârla ROE %87, F/K 3,2, PD/DD 2,8
    s["KTL"] = dict(sektor="Finansal kiralama/faktoring", pddd=2.8, roe=0.87, fk=3.2, piyasa_degeri_mn_tl=9e4,
                    hacim_3a_mn_usd=30)
    return pd.DataFrame(s).T.infer_objects()


CEYREK = pd.Series([1.0e9, 1.2e9, 1.7e9, 2.5e9, 3.3e9, 3.4e9, 19.7e9],
                   index=["2024/12", "2025/3", "2025/6", "2025/9", "2025/12", "2026/3", "2026/6"])


def test_tek_seferlik_ceyrek_ayiklanir():
    t = fa.tek_seferlik(CEYREK)
    assert [c[0] for c in t["ceyrekler"]] == ["2026/6"]
    assert 0.3 < t["oran"] < 0.5
    assert "tek seferlik" in fa.tek_seferlik_metni(t)


def test_duzenli_kar_tek_seferlik_sayilmaz():
    t = fa.tek_seferlik(pd.Series([1.0, 1.1, 1.3, 1.2, 1.4, 1.5, 1.6]) * 1e9)
    assert t["oran"] == 1.0 and not t["ceyrekler"]
    assert fa.tek_seferlik(pd.Series([1.0, 2.0])) is None


def test_likit_olmayan_alt_grupta_birlesik_finans_havuzu():
    ev = _evren()
    assert "FKT" not in fa.havuz(ev, "KTL") and "SGR" in fa.havuz(ev, "KTL")
    s = aa.hesapla("KTL", ev, 14.5, alt={}, tekrar=fa.tek_seferlik(CEYREK))
    adlar = {m["model"] for m in s["modeller"]}
    assert adlar == {"PD/DD–ROE", "F/K (tekrarlayan kâr)"}
    assert s["alt"] is not None and s["alt"] < 14.5   # tekrarlayan kârla fiyat aralığın üstünde
    assert s["tek_seferlik"] and "2026/6" in s["tek_seferlik"]
    assert "tek seferlik kâr hariç" in aa.ozet_metni(s, 14.5)


def test_tek_seferlik_ayiklanmazsa_ucuz_gorunur():
    ev = _evren()
    tam = aa.hesapla("KTL", ev, 14.5, alt={})
    ayik = aa.hesapla("KTL", ev, 14.5, alt={}, tekrar=fa.tek_seferlik(CEYREK))
    orta = lambda s: max(m["fiyatlar"][1] for m in s["modeller"])
    assert orta(tam) > orta(ayik)
