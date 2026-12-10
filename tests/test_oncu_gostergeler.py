import pandas as pd

from src import oncu_gostergeler as og
from src import oncu_test as ot


def _evds():
    q = [f"{y}Q{c}" for y in range(2018, 2024) for c in (1, 2, 3, 4)]
    usd = [10, 40, 5, 20, 30, 15, 50, 0, 25, 35, 8, 18, 22, 44, 12, 28, 3, 33, 17, 9, 26, 14, 38, 6]
    return pd.DataFrame({"USD": usd, "TUFE": [10.0] * len(q), "C24": range(len(q)), "BCD": [1.0] * len(q)},
                        index=pd.Index(q, name="ceyrek"))


def _birikimli(tek: dict) -> dict:
    """{'2019Q1': x, ...} tek çeyrek -> yıl başından birikimli."""
    out, top = {}, {}
    for q in sorted(tek):
        y = q[:4]
        top[y] = top.get(y, 0) + tek[q]
        out[q] = top[y]
    return out


def test_tek_ceyrek_birikimliden():
    v = {"satis": {"2020Q1": 10, "2020Q2": 25, "2020Q3": 45}}
    assert og.tek_ceyrek(v, "satis", 2020, 1) == 10
    assert og.tek_ceyrek(v, "satis", 2020, 3) == 20
    assert og.tek_ceyrek(v, "satis", 2020, 4) is None
    assert og.tek_ceyrek({"satis": {"2020Q3": 45}}, "satis", 2020, 3) is None


def test_reel_buyume_ve_kur():
    assert abs(og.reel_buyume(132, 100, 20) - 0.10) < 1e-9
    assert og.reel_buyume(100, 0, 20) is None
    e = _evds()
    assert abs(og.reel_kur(e, "2018Q2") - (1.4 / 1.1 - 1)) < 1e-9
    assert og.reel_kur(e, "2030Q1") is None


def test_marj_ivmesi():
    v = {"satis": {"2019Q1": 100, "2020Q1": 100}, "brut": {"2019Q1": 20, "2020Q1": 30}}
    assert abs(og.marj_ivmesi(v, 2020, 1) - 0.10) < 1e-9


def test_kur_duyarliligi_doviz_gelirli_sirket_pozitif():
    e = _evds()
    tek, satis = {}, 100.0
    gecmis = {}
    for q in e.index:
        y, c = int(q[:4]), int(q[-1])
        onceki = gecmis.get(f"{y - 1}Q{c}", 100.0)
        satis = onceki * (1 + e.at[q, "USD"] / 100)     # satış dolarla birebir büyüyor
        gecmis[q] = satis
        tek[q] = satis
    v = {"satis": _birikimli(tek)}
    b = og.kur_duyarliligi(v, e, 2023, 4, min_ceyrek=8)
    assert b is not None and b > 0.8
    assert og.kur_duyarliligi(v, e, 2019, 4, min_ceyrek=8) is None   # yeterli geçmiş yok


def test_eslesme_ve_seriler_tutarli():
    ayar = og.ayarlar()
    for seri in ayar["eslesme"]:
        assert seri in ayar["seriler"], seri
    tum = [h for hs in ayar["eslesme"].values() for h in hs]
    assert len(tum) == len(set(tum)), "bir hisse iki sektöre eşlenmiş"
    assert og.hisse_serisi("TAVHL", ayar) == "YOLCU_GELIR"
    assert og.hisse_serisi("EREGL", ayar) == "C24"
    assert og.hisse_serisi("GARAN", ayar) is None
    if not og.EVDS_DOSYA.exists():  # veri gizli depoda; açık repoda yalnız eşleme denetlenir
        return
    evds = og.evds_tablosu()
    for seri in list(ayar["eslesme"]) + ["BCD", "USD", "TUFE"]:
        assert seri in evds.columns, seri


def test_son_aciklanan_dorduncu_ceyrek_gecikmesi():
    assert ot.son_aciklanan(2024, 3) == (2024, 2)
    assert ot.son_aciklanan(2024, 1) == (2023, 3)   # 2023Q4 bilançosu Mart sonunda henüz zorunlu değil


def test_bilanco_surprizi_tanimi():
    tek = {"2019Q1": 10, "2019Q2": 10, "2019Q3": 10, "2019Q4": 10, "2020Q1": 20}
    v = {"net": _birikimli(tek)}
    assert ot.bilanco_surprizi(v, 2020, 1) is True
    tek["2020Q1"] = 12
    assert ot.bilanco_surprizi({"net": _birikimli(tek)}, 2020, 1) is False


def test_kararlar():
    s = {"kor_satis": 0.2, "kor_satis_once": 0.3, "kor_satis_sonra": 0.1, "ust_satis": 0.1, "alt_satis": -0.1}
    assert ot.bilanco_karari(s) == "öngörüyor"
    s["kor_satis_sonra"] = -0.05
    assert ot.bilanco_karari(s) == "zayıf"
    assert ot.bilanco_karari({"kor_satis": -0.1}) == "öngörmüyor"
    g = {"ust_eu12": 0.10, "alt_eu12": -0.02, "eu12_fark_once": 0.08, "eu12_fark_sonra": 0.06}
    assert ot.getiri_karari(g) == "öngörüyor"
    g["eu12_fark_sonra"] = -0.02
    assert ot.getiri_karari(g) == "öngörmüyor"


def test_olc_ve_rapor_sentetik():
    rows = []
    for i in range(60):
        rows.append({"kod": f"H{i % 6}", "ceyrek": f"{2018 + i // 12}Q{i % 4 + 1}", "yil": 2018 + i // 12,
                     "seri": "C24", "sinyal": float(i), "satis_reel": i / 100, "faaliyet_artti": i > 30,
                     "surpriz": i > 45, "endeks_ustu_6": 0.0, "endeks_ustu_12": i / 200,
                     "enflasyonu_yendi_12": i > 20})
    df = pd.DataFrame(rows)
    o = ot.olc(df, "sinyal")
    assert o["kor_satis"] > 0.99 and o["ust_faaliyet"] == 1.0
    assert o["bilanco_karari"] == "öngörüyor"
    o2 = ot.olc(df.head(10), "sinyal")
    assert o2["yetersiz"]


def test_yorum_satirlari():
    g = {"sektor": {"ad": "Demir-çelik", "ceyrek": "2026Q3", "degisim": -2.5, "toplam_sanayi": 0.2},
         "kur": {"duyarlilik": 0.9, "reel_kur": -0.1, "ceyrek": "2026Q4", "etki": -0.09},
         "marj": {"ceyrek": "2026Q2", "ivme": 0.03, "marj": 0.2}}
    s = og.yorum_satirlari(g)
    assert len(s) == 3 and "azaldı" in s[0] and "döviz geliri" in s[1] and "yükseldi" in s[2]
    assert og.yorum_satirlari({"sektor": None, "kur": None, "marj": None}) == []


def test_hisse_gostergeleri_veri_yoksa_bos():
    g = og.hisse_gostergeleri("YOKBOYLE", v={})
    assert g["sektor"] is None and g["marj"] is None and g["kur"] is None
