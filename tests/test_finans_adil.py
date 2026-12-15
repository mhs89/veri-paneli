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


def test_olagan_ceyrek_son_dort_ceyrekten_ve_guncel_roe():
    """finans_adil_k_olagan_ek: olağan çeyrek son 4 çeyreğin diğer üçü (2,5; 3,3; 3,4 -> 3,3); tekrarlayan ROE bugünkü
    özkaynağa göre (piyasa değeri ÷ PD/DD)."""
    t = fa.tek_seferlik(CEYREK)
    assert abs(t["ceyrekler"][0][2] - 3.3e9) < 1 and abs(t["tekrarlayan"] - (28.9e9 - 16.4e9)) < 1e3
    ev = _evren_banka_disi()
    m, _ = fa.modeller("KTL", ev, 14.5, t["oran"], VARSAYIM, t)
    g = next(x for x in m if x["model"] == "Gerekçeli PD/DD")
    assert abs(g["roe"] - t["tekrarlayan"] / (9e4 * 1e6 / 2.8)) < 1e-9   # eski hesap: %87 × oran
    m2, _ = fa.modeller("KTL", ev, 14.5, t["oran"], VARSAYIM)            # tekrar verilmezse eski davranış
    assert abs(next(x for x in m2 if x["model"] == "Gerekçeli PD/DD")["roe"] - 0.87 * t["oran"]) < 1e-9


def test_duzenli_kar_tek_seferlik_sayilmaz():
    t = fa.tek_seferlik(pd.Series([1.0, 1.1, 1.3, 1.2, 1.4, 1.5, 1.6]) * 1e9)
    assert t["oran"] == 1.0 and not t["ceyrekler"]
    assert fa.tek_seferlik(pd.Series([1.0, 2.0])) is None


VARSAYIM = fa.varsayimlar(tahvil=28.0, enf_bekl=22.0, olagan=False)   # k %33, g %22 (eski k kuralı)


def _evren_banka_disi():
    ev = _evren()
    for i, (p, r, fk) in enumerate([(1.6, 0.30, 6.5), (2.2, 0.40, 7.0), (1.1, 0.20, 8.0), (3.0, 0.45, 9.0)]):
        ev.loc[f"ARK{i}"] = dict(sektor="Aracı kurum", pddd=p, roe=r, fk=fk, piyasa_degeri_mn_tl=2e4,
                                 hacim_3a_mn_usd=5)
    return ev.infer_objects()


def test_varsayimlar_ve_gerekceli_pddd():
    assert abs(VARSAYIM["k"] - 0.33) < 1e-9 and abs(VARSAYIM["g"] - 0.22) < 1e-9
    assert abs(fa.gerekceli_pddd(0.50, 0.33, 0.22) - 0.28 / 0.11) < 1e-9
    assert fa.gerekceli_pddd(0.20, 0.33, 0.22) is None            # ROE büyümenin altında: model yok
    v = fa.varsayimlar(tahvil=0.21, enf_bekl=0.24, olagan=False)   # k − g en az 4 puan
    assert abs(v["k"] - v["g"] - fa.MIN_FARK) < 1e-9 and "çekildi" in v["g_metin"]
    assert fa.varsayimlar(politika=38.0, tufe=31.0, olagan=False)["k_metin"].startswith("politika")
    assert fa.varsayimlar() is None


def test_olagan_ozkaynak_maliyeti():
    """finans_adil_k_olagan: k = (1 + g)(1 + reel faiz) − 1 + risk primi; bugünkü politika faizi/tahvil girmez."""
    v = fa.varsayimlar(politika=39.0, tahvil=37.4, enf_bekl=24.11)
    assert abs(v["k"] - (1.2411 * 1.05 - 1 + 0.05)) < 1e-9 and abs(v["g"] - 0.2411) < 1e-9
    assert "olağan faiz" in v["k_metin"] and "24,1" in v["k_metin"]
    assert fa.varsayimlar(politika=39.0, tufe=31.0)["g_metin"] == "son yıllık enflasyon"
    assert fa.varsayimlar(politika=39.0) is None                     # enflasyon yoksa varsayım yok
    eski = fa.varsayimlar(politika=39.0, enf_bekl=24.11, olagan=False)
    assert abs(eski["k"] - 0.44) < 1e-9
    # Aynı ROE'de olağan k daha yüksek hak edilen PD/DD verir (KTLEV tipi: ROE %55)
    assert fa.gerekceli_pddd(0.55, v["k"], v["g"]) > fa.gerekceli_pddd(0.55, eski["k"], eski["g"])


def test_banka_disi_finans_bankalarla_kiyaslanmaz():
    ev = _evren_banka_disi()
    ev.loc["KTL", "pddd"] = 1.3   # gerekçeli PD/DD aşırı uçta kalmasın
    ev.loc["KTL", "piyasa_degeri_mn_tl"] = 4e4   # bugünkü özkaynak ≈ 30,8 mlr, tekrarlayan ROE ≈ %41
    h = fa.havuz(ev, "KTL")
    assert not any(k.startswith("BNK") for k in h) and "SGR" in h and "FKT" not in h
    assert fa.havuz(ev, "BNK0") and all(k.startswith("BNK") for k in fa.havuz(ev, "BNK0"))
    s = aa.hesapla("KTL", ev, 14.5, alt={}, tekrar=fa.tek_seferlik(CEYREK), varsayim=VARSAYIM)
    adlar = {m["model"] for m in s["modeller"]}
    assert adlar == {"Gerekçeli PD/DD", "F/K (tekrarlayan kâr)"}
    m = next(x for x in s["modeller"] if x["model"] == "Gerekçeli PD/DD")
    assert m["bant"][0] < m["bant"][1] < m["bant"][2]
    assert "banka dışı" in next(x for x in s["modeller"] if x["model"].startswith("F/K"))["kaynak"]
    assert s["tek_seferlik"] and "2026/6" in s["tek_seferlik"]
    assert m["kullanildi"] and s["alt"] is not None
    metin = aa.ozet_metni(s, 14.5)
    assert "tek seferlik kâr hariç" in metin and "hak ediyor" in metin
    assert s["belirsizlik"] == "yüksek"   # tek seferlik + varsayıma dayalı model: iki kademe


def test_varsayim_yoksa_gerekceli_model_yok_bankalar_degismez():
    ev = _evren_banka_disi()
    s = aa.hesapla("KTL", ev, 14.5, alt={}, tekrar=fa.tek_seferlik(CEYREK))
    assert "Gerekçeli PD/DD" not in {m["model"] for m in s["modeller"]}
    b = aa.hesapla("BNK0", ev, 30.0, alt={})
    assert {m["model"] for m in b["modeller"]} == {"PD/DD–ROE", "F/K (tekrarlayan kâr)"}


def test_tarama_fiyati_bugunku_fiyata_olceklenir():
    ev = _evren_banka_disi()
    ev.loc["KTL", "hedef_isy"], ev.loc["KTL", "potansiyel_isy"] = 13.2, 0.0   # tarama fiyatı 13,2
    a = aa.hesapla("KTL", ev, 13.2, alt={}, varsayim=VARSAYIM)
    b = aa.hesapla("KTL", ev, 14.5, alt={}, varsayim=VARSAYIM)
    fa_ = lambda s: [round(x, 6) for m in s["modeller"] for x in m["fiyatlar"]]
    assert fa_(a) == fa_(b)   # değer fiyattan bağımsız; yalnız çarpan bugünkü fiyata göre


def test_eski_yontem_birlesik_havuz():
    ev = _evren_banka_disi()
    fa.GEREKCELI = False
    try:
        assert any(k.startswith("BNK") for k in fa.havuz(ev, "KTL"))
    finally:
        fa.GEREKCELI = True


def test_tek_seferlik_ayiklanmazsa_ucuz_gorunur():
    ev = _evren()
    ev = _evren_banka_disi()
    tam = aa.hesapla("KTL", ev, 14.5, alt={}, varsayim=VARSAYIM)
    ayik = aa.hesapla("KTL", ev, 14.5, alt={}, tekrar=fa.tek_seferlik(CEYREK), varsayim=VARSAYIM)
    orta = lambda s: max(m["fiyatlar"][1] for m in s["modeller"])
    assert orta(tam) > orta(ayik)


def test_aracı_kurum_reel_gerekceli_pddd():
    """finans_adil_reel: TMS 29 uygulayan aracı kurumda ROE reeldir; ROE enflasyonun altında olsa da model çıkar
    (ISMEN, 15.12.2026: ROE %23 < enflasyon %24, eski formülde PD/DD modeli yoktu)."""
    ev = _evren_banka_disi()
    ev.loc["ISM"] = dict(sektor="Aracı kurum", pddd=1.3, roe=0.23, fk=6.0, piyasa_degeri_mn_tl=3e4, hacim_3a_mn_usd=20)
    ev = ev.infer_objects()
    v = fa.varsayimlar(tahvil=0.39, enf_bekl=0.241)
    m, _ = fa.modeller("ISM", ev, 40.0, 1.0, v)
    reel = next(x for x in m if x["model"] == "Gerekçeli PD/DD (reel)")
    kr = fa.reel_k(v["k"], v["g"])
    assert abs(reel["bant"][1] - 0.23 / kr) < 1e-9 and reel["bant"][0] < reel["bant"][1] < reel["bant"][2]
    assert not any(x["model"] == "Gerekçeli PD/DD" for x in m)
    s = aa.hesapla("ISM", ev, 40.0, alt={}, varsayim=v)
    assert "reel" in aa.ozet_metni(s, 40.0) or s.get("alt") is None
    # Kiralama/faktoring (BDDK, nominal) eski formülde kalır
    m2, _ = fa.modeller("KTL", ev, 14.0, 1.0, v)
    assert not any(x["model"] == "Gerekçeli PD/DD (reel)" for x in m2)
