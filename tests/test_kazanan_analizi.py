import numpy as np
import pandas as pd

from src import kazanan_analizi as ka


def _seri(seed, n_gun=2900, bas="2015-01-01", trend=0.0004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(bas, periods=n_gun)
    k = 10 * np.exp(np.cumsum(rng.normal(trend, 0.02, len(idx))))
    return pd.DataFrame({"Open": k, "High": k * 1.01, "Low": k * 0.99, "Close": k,
                         "Volume": rng.integers(1e5, 1e7, len(idx)).astype(float)}, index=idx)


def _veri(n=60):
    gunluk = {f"H{i:02d}": _seri(i, trend=0.0002 + i * 0.00002) for i in range(n)}
    gunluk["YENI"] = _seri(999, n_gun=900, bas="2023-01-02")  # 2023 halka arzı
    endeks = _seri(1234)
    olaylar = {"H01": ka.sermaye_olaylari(pd.DataFrame(
        {"Capital": [1e8, 2e8], "RightsIssue": [0, 0], "BonusFromCapital": [50, 100], "BonusFromDividend": [0, 0]},
        index=pd.to_datetime(["2019-05-01", "2021-03-01"])))}
    pay = {k: 1e8 for k in gunluk}
    return gunluk, endeks, olaylar, pay


def test_sermaye_ozellikleri_ve_carpan():
    ol = ka.sermaye_olaylari(pd.DataFrame(
        {"Capital": [2e8, 3e8], "RightsIssue": [0, 50], "BonusFromCapital": [100, 0], "BonusFromDividend": [0, 0]},
        index=pd.to_datetime(["2021-03-01", "2022-03-01"])))
    o = ka.sermaye_ozellikleri(ol, pd.Timestamp("2021-06-01"))
    assert o["bedelsiz_12a"] and o["bedelsiz_buyuk_12a"] and not o["bedelli_12a"]
    # 2022'deki %50 bedelli, 2021 sonundaki pay sayısını 1/1.5'e indirir; bedelsiz fiyat düzeltmesinde zaten var
    assert abs(ka.pay_sayisi_carpani(ol, pd.Timestamp("2021-06-01")) - 1 / 1.5) < 1e-9
    assert abs(ka.pay_sayisi_carpani(ol, pd.Timestamp("2020-06-01")) - (2 / 2) / 1.5) < 1e-9
    assert ka.sermaye_olaylari(None).empty


def test_ozellikler_gelecegi_gormez():
    gunluk, endeks, olaylar, pay = _veri(30)
    t = pd.Timestamp("2021-06-15")
    a = ka.kesit(t, gunluk, endeks, olaylar, pay, {}, endeks.index[0])
    # t'den sonrasını boz: özellikler aynı kalmalı (yalnızca ileri getiriler değişir)
    bozuk = {k: g.assign(Close=np.where(g.index > t, g["Close"] * 3, g["Close"])) for k, g in gunluk.items()}
    b = ka.kesit(t, bozuk, endeks, olaylar, pay, {}, endeks.index[0])
    for s in ("gg6", "gg12", "gg36", "zirveye_uzaklik", "oynaklik", "piyasa_degeri", "olcek"):
        pd.testing.assert_series_equal(a[s], b[s].reindex(a.index), check_names=False)
    assert (b["goreceli12"] != a["goreceli12"]).any()


def test_halka_arz_ve_olcek():
    gunluk, endeks, olaylar, pay = _veri(40)
    df = ka.kesit(pd.Timestamp("2024-06-14"), gunluk, endeks, olaylar, pay, {}, endeks.index[0], n=250)
    assert bool(df.at["YENI", "halka_arz_2y"])
    assert not df.drop("YENI")["halka_arz_2y"].any()
    assert set(df["olcek"]) <= {"büyük", "orta", "küçük"}
    assert (df["olcek"] == "büyük").sum() == ka.N_BUYUK


def test_tam_akis_rapor_uretir():
    gunluk, endeks, olaylar, pay = _veri(60)
    kes = {t: ka.kesit(t, gunluk, endeks, olaylar, pay, {}, endeks.index[0], {"H01": "Banka"})
           for t in ka.KOHORTLAR}
    kon = {t: ka.kesit(t, gunluk, endeks, olaylar, pay, {}, endeks.index[0]) for t in ka.KONTROL}
    oz12 = ka.ozellik_tablosu(kes, kon)
    assert len(oz12) and {"Kat", "Umut verici", "Kontrol (2025-26)"} <= set(oz12.columns)
    oz6 = ka.ozellik_tablosu(kes, kon, hedef="kazanan6", getiri="goreceli6")
    son = ka.ozellik_tablosu(kes, kon, {k: (v, "ikili") for k, v in ka.SONRADAN.items()})
    kay = ka.kaymak_tablosu(kes)
    buy = ka.buyukler_bugun(gunluk, endeks["Close"], pay, olaylar, {}, pd.Timestamp("2023-12-29"),
                            endeks.index[-1])
    bas = ka.kesit(pd.Timestamp("2020-01-02"), gunluk, endeks, olaylar, pay, {}, endeks.index[0])
    ust, pay_t = ka.donem_kazananlari(bas, gunluk, endeks["Close"], pd.Timestamp("2025-12-31"), olaylar)
    ozet = {"kohort": 10, "evren_ort": 60, "taban12": 0.2, "bilanco_kapsama": 0, "pd_kapsama": 1,
            "sermaye_kapsama": 0.1}
    md = ka.rapor(ozet, oz12, oz6, son, kay, buy, ust, pay_t, ka.sektor_tablosu(kes))
    assert "Hayatta kalma yanılgısı" in md and "kaymağı yenmiş" in md.lower()
    assert len(ust) == 25
    et_t = ka.etiket_tablosu(kes)
    assert set(et_t["Etiket"]) == set(ka.et.ETIKETLER)
    assert "Etiket" in ka.etiket_md(et_t)
    assert "etiket" in kes[ka.KOHORTLAR[-1]] and "deger_tuzagi" in kes[ka.KOHORTLAR[-1]]
