import numpy as np
import pandas as pd

from src import temel_test as tt


def _tablo(donemler, satirlar):
    return pd.DataFrame({d: v for d, v in zip(donemler, zip(*satirlar.values()))}, index=list(satirlar)).astype(float)


def test_kalem_ayikla_finansal_borc_toplanir():
    df = _tablo(["2025Q4", "2026Q1"], {
        "Dönen Varlıklar": [100, 110], "Kısa Vadeli Yükümlülükler": [50, 55], "  Finansal Borçlar": [20, 25],
        "Uzun Vadeli Yükümlülükler": [80, 80], "Finansal Borçlar ": [30, 30], "Finansal Borçlardaki Değişim": [1, 2],
        "Satış Gelirleri": [400, 100], "Dönem Net Kar/Zararı": [40, 12]})
    k = tt.kalemleri_ayikla(df)
    assert k["fin_borc"] == {"2025Q4": 50.0, "2026Q1": 55.0}
    assert k["satis"]["2026Q1"] == 100 and k["net"]["2025Q4"] == 40 and k["donen"]["2026Q1"] == 110


def test_aciklanmis_ceyrek_ve_ttm():
    from datetime import date
    assert tt.aciklanmis_son_ceyrek(date(2025, 12, 15)) == (2025, 3)
    assert tt.aciklanmis_son_ceyrek(date(2025, 4, 15)) == (2024, 4)
    v = {"net": {"2025Q3": 90.0, "2024Q4": 100.0, "2024Q3": 70.0}}
    assert tt.ttm(v, "net", 2025, 3) == 120.0 and tt.ttm(v, "net", 2025, 2) is None


def _sirket(carpan=1.0):
    q = ["2024Q3", "2024Q4", "2025Q3", "2025Q4"]
    birikimli = lambda a, b, c, d: dict(zip(q, [a * carpan, b * carpan, c * carpan, d * carpan]))
    nokta = lambda a, b, c, d: dict(zip(q, [a, b, c, d]))
    return {"satis": birikimli(750, 1000, 900, 1200), "brut": birikimli(225, 300, 300, 400),
            "faaliyet": birikimli(100, 140, 150, 200), "amortisman": birikimli(-20, -30, -25, -35),
            "vergi_oncesi": birikimli(110, 150, 160, 210), "net": birikimli(80, 110, 120, 160),
            "cfo": birikimli(90, 130, 150, 200), "fcf": birikimli(40, 60, 70, 100),
            "varlik": nokta(1500, 1600, 1700, 1800), "donen": nokta(600, 650, 700, 760),
            "kvy": nokta(400, 420, 400, 400), "nakit": nokta(100, 120, 150, 200),
            "fin_borc": nokta(300, 300, 250, 220), "ozkaynak": nokta(800, 850, 950, 1000)}


def test_gostergeler_ve_piotroski():
    g = tt.gostergeler(_sirket(), 2025, 4, piyasa_degeri=1600.0)
    assert abs(g["fk"] - 10.0) < 1e-9 and abs(g["pddd"] - 1.6) < 1e-9
    assert abs(g["fd_favok"] - (1600 + 20) / 235) < 1e-9
    assert abs(g["nakit_donusumu"] - 1.25) < 1e-9 and g["net_borc_favok"] < 0.1
    assert g["brut_marj_degisim"] > 0 and g["piotroski"] == 8.0 and g["tms29"]
    zarar = tt.gostergeler({**_sirket(), "net": {"2025Q4": -10.0, "2024Q4": 50.0}}, 2025, 4, 1600.0)
    assert zarar["fk"] is None and zarar["zarar"]


def test_mali_veri_arsiv_ve_tekli_deneme(tmp_path):
    cagri = []

    def getir(kod, donemler, grup):
        cagri.append((grup, tuple(donemler)))
        if grup != "XI_29":
            return pd.DataFrame()
        if len(donemler) > 1:
            return pd.DataFrame()  # toplu istek boş: tek tek denenmeli
        y, a = donemler[0]
        return _tablo([f"{y}Q{a // 3}"], {"Satış Gelirleri": [100.0], "Dönem Net Kar/Zararı": [10.0]})
    q = [(2025, 1), (2025, 2), (2025, 3)]
    v = tt.mali_veri("X", q, getir=getir, arsiv=tmp_path)
    assert set(v["satis"]) == {"2025Q1", "2025Q2", "2025Q3"}
    n = len(cagri)
    tt.mali_veri("X", q, getir=getir, arsiv=tmp_path)   # arşivden: yeni istek yok
    assert len(cagri) == n


def _dort_donem_getir(cagri):
    """Kaynak gibi: istek başına en çok 4 dönem döndürür (fazlası sessizce düşer)."""
    def getir(kod, donemler, grup):
        cagri.append(tuple(donemler))
        if grup != "XI_29":
            return pd.DataFrame()
        sec = list(donemler)[:4]
        return _tablo([f"{y}Q{a // 3}" for y, a in sec],
                      {"Satış Gelirleri": [100.0] * len(sec), "Dönem Net Kar/Zararı": [10.0] * len(sec)})
    return getir


def test_mali_veri_dort_donem_sinirinda_ceyrek_kacirmaz(tmp_path):
    q = [(y, c) for y in (2023, 2024, 2025) for c in (1, 2, 3, 4)]
    cagri = []
    v = tt.mali_veri("X", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert set(v["satis"]) == {tt.anahtar(*x) for x in q}
    assert all(len(c) <= tt.ISTEK_DONEM for c in cagri)


def test_mali_veri_eski_arsivdeki_bosluklari_yeniden_ister(tmp_path):
    import json
    q = [(2025, 1), (2025, 2), (2025, 3), (2025, 4)]
    # Eski sürüm: 2025Q2 "denendi" diye işaretlenmiş ama verisi yok
    (tmp_path / "X.json").write_text(json.dumps({
        "satis": {"2025Q1": 1.0, "2025Q3": 1.0, "2025Q4": 1.0},
        "_ceyrekler": ["2025Q1", "2025Q2", "2025Q3", "2025Q4"]}), encoding="utf-8")
    cagri = []
    v = tt.mali_veri("X", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert "2025Q2" in v["satis"] and cagri and all((2025, 6) in c for c in cagri)
    assert v["_surum"] == tt.ARSIV_SURUM
    n = len(cagri)
    tt.mali_veri("X", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert len(cagri) == n


def _evren(n=40, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", "2026-12-01")
    gunluk, mali = {}, {}
    for i in range(n):
        c = pd.Series(10 * np.exp(np.cumsum(rng.normal(0.0008 + 0.00005 * i, 0.02, len(idx)))), idx)
        gunluk[f"H{i}"] = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1e6 * (i + 1)})
        mali[f"H{i}"] = {k: {f"{y}Q{q}": v * (1 + 0.02 * i) * (q / 4 if k in tt.AKIS else 1)
                             for y in range(2018, 2027) for q in (1, 2, 3, 4)}
                         for k, v in {"satis": 1000, "brut": 300, "faaliyet": 150, "amortisman": -30,
                                      "vergi_oncesi": 160, "net": 100 + 5 * i, "cfo": 120, "fcf": 60,
                                      "varlik": 2000, "donen": 800, "kvy": 500, "nakit": 100, "fin_borc": 300,
                                      "ozkaynak": 1000}.items()}
    endeks = pd.Series(np.linspace(100, 300, len(idx)), idx)
    return gunluk, mali, endeks


def test_uctan_uca_kesit_skor_ve_rapor():
    gunluk, mali, endeks = _evren()
    pay = {k: 100.0 for k in gunluk}
    tarihler = tt.test_tarihleri("2020-04-01", "2026-06-30")
    kes = {t: tt.skorla(tt.kesit(t, gunluk, endeks, pay, mali), {}) for t in tarihler}
    t0 = tarihler[0]
    assert kes[t0]["fk"].notna().all() and kes[t0]["skor_a"].between(1, 5).all()
    assert len(tt.secilenler(kes[t0], "skor_b")) == 10
    enf = pd.Series(np.linspace(1, 3, len(endeks)), endeks.index)
    ref = {t: d for t, d in kes.items() if t <= tt.REFERANS[1]}
    g = tt.gosterge_testi(ref, gunluk, enf, 365)
    assert len(g) == len(tt.GOSTERGELER) and g["Dönem"].max() > 10
    alti = {t: d for t, d in kes.items() if t.month in (6, 12)}
    kiyas = {"BIST 100": endeks, "TÜFE": enf}
    d = tt.donem_tablosu(alti, gunluk, kiyas)
    assert d["A. Mevcut skor 12 ay"].notna().sum() >= 10
    m = tt.rapor(g, g, d[pd.to_datetime(d["Tarih"]) <= tt.REFERANS[1]],
                 d[pd.to_datetime(d["Tarih"]) > tt.REFERANS[1]], list(kiyas), {"oran": 1.0, "hisse": 40, "donem": 20})
    assert "Her 6 ayda bir" in m and "Piotroski" in m and "2026 kontrolü" in m and "dönemin" in m


# ----------------------------------------------------------------- düşen bıçak filtresi (ön kayıt 11.12.2026)
def test_reel_kar_degisim(monkeypatch):
    from src import tms29
    monkeypatch.setattr(tms29, "carpan", lambda h, k, endeks=None: None)
    assert abs(tt.reel_kar_degisim(120.0, 100.0, (2025, 4), (2024, 4)) - 0.2) < 1e-9   # TÜFE yoksa nominal
    monkeypatch.setattr(tms29, "carpan", lambda h, k, endeks=None: 1.3)
    assert abs(tt.reel_kar_degisim(120.0, 100.0, (2025, 4), (2024, 4)) - (120 / 130 - 1)) < 1e-9
    assert tt.reel_kar_degisim(-5.0, 100.0, (2025, 4), (2024, 4)) == -1.0
    assert tt.reel_kar_degisim(50.0, -10.0, (2025, 4), (2024, 4)) is None
    assert tt.reel_kar_degisim(None, 100.0, (2025, 4), (2024, 4)) is None


def _bicak_df():
    return pd.DataFrame({
        "gg26": [-0.2, -0.2, 0.1, -0.2, -0.2],
        "ort_ustu": [False, False, False, True, False],
        "reel_kar_degisim": [-0.3, 0.1, -0.3, -0.3, np.nan],
        "skor_a": [4.5, 4.4, 4.3, 4.2, 4.1], "deger_tuzagi": [False] * 5,
    }, index=["MAVI", "KARI_ARTAN", "FIYATI_GUCLU", "ORT_USTU", "VERI_YOK"])


def test_dusen_bicak_uc_kosul_birden():
    b = tt.dusen_bicak(_bicak_df())
    assert list(b[b].index) == ["MAVI"]


def test_skor_c_bicagi_secmez_a_secer():
    df = _bicak_df()
    df["skor_c"] = df["skor_a"]
    df["dusen_bicak"] = tt.dusen_bicak(df)
    assert "MAVI" in tt.secilenler(df, "skor_a", 5)
    assert "MAVI" not in tt.secilenler(df, "skor_c", 5) and len(tt.secilenler(df, "skor_c", 5)) == 4


def test_bicak_karari():
    a, c = "A. Mevcut skor", "C. Mevcut skor, düşen bıçak hariç"
    donem = pd.DataFrame({f"{a} 6 ay": [0.1, 0.2], f"{c} 6 ay": [0.12, 0.2],
                          f"{a} 12 ay": [0.3, 0.4], f"{c} 12 ay": [0.3, 0.45]})
    iyi = {"donem": 10, "bicak": 0.1, "diger": 0.3, "fark": -0.2, "geride_pay": 0.7, "ort_adet": 6}
    gecti, neden = tt.bicak_karari(iyi, {**iyi, "geride_pay": 0.6}, donem)
    assert gecti and not neden
    gecti, neden = tt.bicak_karari({**iyi, "geride_pay": 0.5}, iyi, donem)
    assert not gecti and any("%50" in n for n in neden)
    gecti, _ = tt.bicak_karari({"donem": 5}, iyi, donem)
    assert not gecti
    kotu = donem.assign(**{f"{c} 12 ay": [0.2, 0.3]})
    gecti, neden = tt.bicak_karari(iyi, iyi, kotu)
    assert not gecti and any("12 ay" in n for n in neden)
    md = tt.bicak_md(iyi, iyi, donem)
    assert "GEÇTİ" in md and "Düşen bıçak" in md


def test_bicak_testi_kesitte():
    t = pd.Timestamp("2022-06-15")
    gun = pd.bdate_range("2021-01-01", "2023-12-31")
    gunluk, idx = {}, [f"H{i}" for i in range(30)]
    for i, k in enumerate(idx):
        egim = -0.0005 if i < 5 else 0.0005
        fiyat = 100 * np.exp(egim * np.arange(len(gun)))
        gunluk[k] = pd.DataFrame({"Open": fiyat, "Close": fiyat, "Volume": 1.0}, index=gun)
    df = pd.DataFrame({"dusen_bicak": [i < 5 for i in range(30)]}, index=idx)
    b = tt.bicak_testi({t: df}, gunluk, 365)
    assert b["donem"] == 1 and b["fark"] < 0 and b["geride_pay"] == 1.0 and b["ort_adet"] == 5


def test_banka_ve_sigorta_kalemleri():
    banka = pd.DataFrame({"2025Q4": [100.0, 900.0, 5000.0], "2025Q3": [80.0, 850.0, 4900.0]},
                         index=["XXIII. NET DÖNEM KARI/ZARARI", "XVI. ÖZKAYNAKLAR", "TOPLAM VARLIKLAR"])
    k = tt.kalemleri_ayikla(banka)
    assert k["net"]["2025Q4"] == 100.0 and k["ozkaynak"]["2025Q3"] == 850.0
    sigorta = pd.DataFrame({"2025Q4": [7.0, 70.0]}, index=["N- Dönem Net Karı veya Zararı", "Özsermaye Toplamı"])
    k = tt.kalemleri_ayikla(sigorta)
    assert k["net"]["2025Q4"] == 7.0 and k["ozkaynak"]["2025Q4"] == 70.0


def test_mali_veri_kalemsiz_arsivi_yeniden_ister(tmp_path):
    import json
    q = [(2025, 1), (2025, 2), (2025, 3), (2025, 4)]
    (tmp_path / "B.json").write_text(json.dumps({"_surum": 2, "_ceyrekler": ["2025Q1", "2025Q2", "2025Q3", "2025Q4"]}),
                                     encoding="utf-8")
    cagri = []
    v = tt.mali_veri("B", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert cagri and v.get("satis")


def test_mali_veri_surum4_finansman_icin_yeniden_ister(tmp_path):
    import json
    q = [(2025, 1), (2025, 2), (2025, 3), (2025, 4)]
    (tmp_path / "S.json").write_text(json.dumps({
        "_surum": 3, "_grup": "XI_29", "satis": {tt.anahtar(*x): 1.0 for x in q},
        "_ceyrekler": [tt.anahtar(*x) for x in q]}), encoding="utf-8")
    cagri = []
    tt.mali_veri("S", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert cagri   # finansman satırı yok: bir kez yeniden istendi
    n = len(cagri)
    tt.mali_veri("S", q, getir=_dort_donem_getir(cagri), arsiv=tmp_path)
    assert len(cagri) == n   # ikinci kez istenmez


def test_finansman_satirlari_ve_karsilama():
    import pandas as pd
    df = pd.DataFrame({"2025Q4": [100.0, 20.0, -30.0, -5.0]},
                      index=["Satış Gelirleri", "(Esas Faaliyet Dışı) Finansal Gelirler",
                             "(Esas Faaliyet Dışı) Finansal Giderler (-)", "Vergi Öncesi Diğer Gelir ve Giderler"])
    k = tt.kalemleri_ayikla(df)
    assert k["fin_gelir"]["2025Q4"] == 20.0 and k["fin_gider"]["2025Q4"] == -30.0 and k["vo_diger"]["2025Q4"] == -5.0
