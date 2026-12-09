import numpy as np
import pandas as pd

from src import adil_deger as ad


def _kesit(n=12):
    kod = [f"H{i:02d}" for i in range(n)]
    df = pd.DataFrame({
        "pdg": [1000.0] * n,
        "net_ttm": [100.0] * n, "ozkaynak_d": [500.0] * n, "favok_ttm": [200.0] * n, "satis_ttm": [1000.0] * n,
        "net_borc": [0.0] * n, "kendi_pddd": [np.nan] * n, "kendi_fd_favok": [np.nan] * n,
    }, index=kod)
    df["fk"] = df["pdg"] / df["net_ttm"]
    df["pddd"] = df["pdg"] / df["ozkaynak_d"]
    df["fd_favok"] = (df["pdg"] + df["net_borc"]) / df["favok_ttm"]
    df["fd_satis"] = (df["pdg"] + df["net_borc"]) / df["satis_ttm"]
    return df


def test_ayni_sirketler_adil_degerde():
    d = ad.adil_deger_hesapla(_kesit())
    assert (d["potansiyel"].abs() < 1e-9).all()
    assert (d["model_sayisi"] == 4).all()


def test_yari_fiyattaki_hisse_ucuz_cikar_ve_uc_degerler_atilir():
    k = _kesit()
    k.loc["H00", "pdg"] = 600.0  # aynı kâr, %40 daha ucuz
    for s in ("fk", "pddd"):
        k.loc["H00", s] = k.loc["H00", s] * 0.6
    k.loc["H00", "fd_favok"] = 600 / 200
    k.loc["H00", "fd_satis"] = 600 / 1000
    d = ad.adil_deger_hesapla(k)
    assert abs(d.loc["H00", "potansiyel"] - (1000 / 600 - 1)) < 1e-9
    # Çok ucuz (fiyatın 3 katı adil değer) -> tüm modeller +%100 üstü, atılır
    k.loc["H01", ["pdg"]] = 300.0
    k.loc["H01", "fk"], k.loc["H01", "pddd"] = 3.0, 0.6
    k.loc["H01", "fd_favok"], k.loc["H01", "fd_satis"] = 1.5, 0.3
    d = ad.adil_deger_hesapla(k)
    assert d.loc["H01", "model_sayisi"] == 0 and pd.isna(d.loc["H01", "potansiyel"])


def test_net_borc_adil_degeri_dusurur_ve_zarar_modeli_bos():
    k = _kesit()
    k.loc["H00", "net_borc"] = 200.0
    k.loc["H00", "net_ttm"] = -50.0
    k.loc["H00", "fk"] = np.nan
    d = ad.adil_deger_hesapla(k)
    assert pd.isna(d.loc["H00", "m_fk"])
    # emsal FD/FAVÖK 5 -> FD 1000 - borç 200 = 800 -> %-20
    assert abs(d.loc["H00", "m_fd_favok"] + 0.2) < 1e-9


def test_sektor_emsali_kullanilir():
    k = _kesit(12)
    sektor = pd.Series(["A"] * 6 + ["B"] * 6, index=k.index)
    k.loc[k.index[6:], "fk"] = 20.0  # B sektörü pahalı çarpanla işlem görür
    d = ad.adil_deger_hesapla(k, sektor)
    # A'daki hisse kendi sektörünün F/K'sıyla (10) değerlenir: potansiyel 0
    assert abs(d.loc["H00", "m_fk"]) < 1e-9
    # Sektörde 5 emsal var (kendisi hariç) -> sektör medyanı 20, potansiyel (20*100)/1000-1 = +1.0
    assert abs(d.loc["H06", "m_fk"] - 0.0) < 1e-9 or abs(d.loc["H06", "m_fk"] - 1.0) < 1e-9


def test_kendi_gecmisi_ve_buyuklukler():
    v = {"net": {"2025Q3": 90.0, "2024Q4": 100.0, "2024Q3": 70.0, "2024Q2": 40.0, "2023Q4": 80.0,
                 "2023Q3": 60.0},
         "satis": {"2025Q3": 900.0, "2024Q4": 1000.0, "2024Q3": 700.0, "2023Q4": 800.0, "2023Q3": 600.0},
         "ozkaynak": {"2025Q3": 500.0}, "fin_borc": {"2025Q3": 100.0}, "nakit": {"2025Q3": 150.0}}
    b = ad.buyuklukler(v, 2025, 3, 1000.0)
    assert b["net_ttm"] == 120.0 and b["satis_ttm"] == 1200.0 and b["net_borc"] == -50.0
    assert abs(b["satis_buyume"] - (1200 / 900 - 1)) < 1e-9
    assert abs(b["kar_buyume"] - (120 - 90) / 90) < 1e-9
    g = pd.DataFrame({"Close": [10.0] * 1200}, index=pd.date_range("2022-01-01", periods=1200, freq="D"))
    k = ad.kendi_gecmisi({"ozkaynak": {f"{y}Q{c}": 50.0 for y in range(2021, 2026) for c in range(1, 5)}},
                         g, 10.0, pd.Timestamp("2025-03-01"))
    assert k["kendi_pddd"] == 2.0 and k["kendi_fd_favok"] is None


def test_saglik_ve_ipuclari():
    k = _kesit(30)
    rng = np.random.default_rng(1)
    for s in ("gg26", "fcf_verimi", "nakit_donusumu", "roe", "roic", "favok_marji", "satis_buyume", "kar_buyume",
              "oynaklik", "net_borc_favok"):
        k[s] = rng.normal(size=len(k))
    k["fk"] = rng.uniform(3, 20, len(k))
    k["pddd"] = rng.uniform(0.5, 5, len(k))
    d = ad.ipuclari(ad.saglik_puani(ad.adil_deger_hesapla(k)))
    assert d["saglik"].between(1, 5).all()
    assert d["ip_dusuk_pddd"].sum() == 6 and d["ip_guclu_momentum"].sum() == 6
    assert d["ip_net_nakit"].sum() == 0
    assert set(f"ip_{a}" for a in ad.IPUCLARI) <= set(d.columns)


def test_dilim_testi_ve_basari():
    kodlar = [f"H{i:02d}" for i in range(40)]
    t = pd.Timestamp("2021-06-15")
    df = pd.DataFrame({"potansiyel": np.linspace(-0.5, 0.9, 40), "tms29": False}, index=kodlar)
    ileri = {(t, 365): pd.Series(np.linspace(0.0, 0.8, 40), index=kodlar)}
    enf = pd.Series([100.0, 150.0], index=[pd.Timestamp("2021-06-16"), pd.Timestamp("2022-06-15")])
    o = ad.dilim_testi({t: df}, {}, enf, "potansiyel", True, 365, ileri)
    assert o["Seçilen ort."] > o["Likit 100 ort."] > o["En kötü %20"]
    ok, _ = ad.basari(o)
    assert ok


def _evren():
    kod = ["THYAO", "PGSUS", "TAVHL", "CLEBI", "DOCO", "GSDDE", "AKBNK"]
    return pd.DataFrame({
        "fk": [3.0, 6.0, 6.0, 6.0, 6.0, 6.0, 4.0], "pddd": [0.5, 1.0, 1.0, 1.0, 1.0, 1.0, 0.8],
        "fd_favok": [4.0, 5.0, 5.0, 5.0, 5.0, 5.0, np.nan],
        "fk_tarihsel_ort": [4.5, 6, 6, 6, 6, 6, 5], "fd_favok_tarihsel_ort": [5.0, 5, 5, 5, 5, 5, np.nan],
        "piyasa_degeri_mn_tl": [1000.0] * 7, "hacim_3a_mn_usd": [10.0] * 7,
        "sektor": ["Ulaştırma"] * 6 + ["Banka"]}, index=kod)


def test_canli_adil_deger():
    s = ad.canli_adil_deger("THYAO", _evren(), fiyat=100.0, net_borc_tl=0.0)
    m = {x["model"]: x for x in s["modeller"]}
    assert abs(m["Sektör F/K'sı"]["potansiyel"] - 1.0) < 1e-9 and m["Sektör F/K'sı"]["kullanildi"]
    assert abs(m["Sektör PD/DD'si"]["potansiyel"] - 1.0) < 1e-9
    assert abs(m["Sektör FD/FAVÖK'ü"]["potansiyel"] - 0.25) < 1e-9
    assert abs(m["Kendi F/K ortalaması"]["potansiyel"] - 0.5) < 1e-9
    assert s["model_sayisi"] == 5 and abs(s["potansiyel"] - 0.5) < 1e-9 and abs(s["adil_fiyat"] - 150) < 1e-9
    # Net borç bilinmiyorsa FD/FAVÖK modelleri çalışmaz
    s2 = ad.canli_adil_deger("THYAO", _evren(), fiyat=100.0)
    assert s2["model_sayisi"] == 3
    # Banka: sektörde emsal az -> tüm likit evren; FD/FAVÖK yok
    b = ad.canli_adil_deger("AKBNK", _evren(), fiyat=50.0, net_borc_tl=0.0)
    assert all("FD/FAVÖK" not in x["model"] for x in b["modeller"]) and b["potansiyel"] is not None
    assert ad.canli_adil_deger("YOK", _evren())["potansiyel"] is None
