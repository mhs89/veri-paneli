import io
import zipfile

import numpy as np
import pandas as pd
import yaml

from src import uzun_donem_testi as ud


def test_adres_koseli_parantezli():
    assert ud.adres("all_factors").endswith("/%5Btur%5D_%5Ball_factors%5D_%5Bmonthly%5D_%5Bvw_cap%5D.zip")


def test_newey_west_t_bagimsiz_veride_klasik_t_ye_yakin():
    x = np.random.default_rng(1).normal(0.01, 0.05, 2000)
    klasik = x.mean() / (x.std() / np.sqrt(len(x)))
    assert abs(ud.newey_west_t(x, 6) - klasik) < 0.6
    assert np.isnan(ud.newey_west_t(x[:10]))


def test_newey_west_otokorelasyonda_daha_temkinli():
    rng = np.random.default_rng(2)
    e = rng.normal(0, 0.05, 600)
    x = 0.005 + np.convolve(e, np.ones(6) / 6, mode="same")   # örtüşen ortalama: pozitif otokorelasyon
    klasik = x.mean() / (x.std() / np.sqrt(len(x)))
    assert ud.newey_west_t(x, 6) < klasik


def test_karar_esikleri():
    iyi = {"ort": 0.01, "t": 2.5, "ort_once": 0.01, "ort_sonra": 0.005, "ort_son10": 0.002}
    assert ud.karar(iyi) == "DESTEKLENİYOR"
    assert ud.karar({**iyi, "ort_son10": -0.001}) == "ZAYIF DESTEK"
    assert ud.karar({**iyi, "t": 1.5}) == "ZAYIF DESTEK"
    assert ud.karar({**iyi, "t": 0.8}) == "DESTEKLENMİYOR"
    assert ud.karar({**iyi, "ort": -0.01}) == "DESTEKLENMİYOR"
    assert ud.karar({"ay": 0}) == "DESTEKLENMİYOR"
    assert ud.grup_karari(["ZAYIF DESTEK", "DESTEKLENMİYOR"]) == "zayıf kanıt"
    assert ud.grup_karari(["DESTEKLENMİYOR"]).startswith("kanıt yok")


def _jkp(adlar, ort, n=420, tohum=3):
    rng = np.random.default_rng(tohum)
    tarih = pd.date_range("1990-01-31", periods=n, freq="ME")
    return pd.concat([pd.DataFrame({"location": "tur", "name": a, "date": tarih,
                                    "ret": rng.normal(m, 0.03, n)}) for a, m in zip(adlar, ort)])


def test_degerlendir_ve_rapor():
    f = [a for _, _, a, d in ud.ESLEME if d == "factors"]
    th = [a for _, _, a, d in ud.ESLEME if d == "themes"]
    veri = {"factors": _jkp(f, [0.012 if a == "niq_su" else -0.005 for a in f]),
            "themes": _jkp(th, [0.0] * len(th), tohum=4)}
    t = ud.degerlendir(veri)
    assert len(t) == len(ud.ESLEME)
    assert t.set_index("jkp").at["niq_su", "karar"] == "DESTEKLENİYOR"
    assert t.set_index("jkp").at["be_me", "karar"] == "DESTEKLENMİYOR"
    md = ud.rapor(t)
    assert "Kâr yönü:** Türkiye'de kanıtı var" in md and "CC BY-NC 4.0" in md and "yatırım tavsiyesi değildir" in md


def test_degerlendir_veri_yoksa_patlamaz():
    t = ud.degerlendir({})
    assert (t["karar"] == "DESTEKLENMİYOR").all()
    assert "Değerleme" in ud.rapor(t)


def test_indir_zipten_okur_ve_arsivler(tmp_path):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("[tur]_[all_themes]_[monthly]_[vw_cap].csv",
                   "location,name,freq,weighting,n_factors,date,ret\ntur,value,monthly,vw_cap,5,1991-04-30,na\n"
                   "tur,value,monthly,vw_cap,5,1991-05-31,0.02\n")
    cagri = []
    getir = lambda u: (cagri.append(u), tampon.getvalue())[1]   # noqa: E731
    df = ud.indir("all_themes", klasor=tmp_path, getir=getir)
    assert len(df) == 2 and df["ret"].isna().sum() == 1 and len(cagri) == 1
    ud.indir("all_themes", klasor=tmp_path, getir=getir)
    assert len(cagri) == 1   # ikinci kez ağa çıkmaz


def test_on_kayit_var():
    d = yaml.safe_load(open(ud.KOK / "config" / "on_kayit.yaml", encoding="utf-8"))
    assert any(k["test"] == "uzun_donem_testi" for k in d["kayitlar"])


# ----------------------------------------------------------------- yeni skor ağırlıkları (ön kayıt: yeni_skor_agirlik)
def _gruplar(ortalamalar, n=240, tohum=5):
    rng = np.random.default_rng(tohum)
    tarih = pd.date_range("2006-01-31", periods=n, freq="ME")
    return pd.DataFrame({k: rng.normal(m, 0.02, n) for k, m in ortalamalar.items()}, index=tarih)


def test_agirlik_kurali_t_orantili_tavanli_momentum_ilimli():
    g = _gruplar({"Temettü": 0.02, "Ucuzluk": 0.006, "Kâr yönü": 0.008, "Momentum": 0.001,
                  "Kalite": -0.01, "Düşük borç": 0.0, "Düşük oynaklık": -0.002})
    w, t = ud.agirliklari_bul(g)
    assert abs(sum(w.values()) - 1) < 1e-9
    assert w["Kalite"] == 0 and w["Düşük oynaklık"] == 0
    assert max(v for k, v in w.items() if k != "Momentum") <= ud.TAVAN + 1e-9
    if g.loc["2016":"2021", "Momentum"].mean() > 0:
        assert ud.MOM_TABAN - 1e-9 <= w["Momentum"] <= ud.MOM_TAVAN + 1e-9
    else:
        assert w["Momentum"] == 0


def test_momentum_negatifse_sifir():
    g = _gruplar({"Temettü": 0.02, "Ucuzluk": 0.0, "Kâr yönü": 0.0, "Momentum": -0.02,
                  "Kalite": 0.0, "Düşük borç": 0.0, "Düşük oynaklık": 0.0})
    w, _ = ud.agirliklari_bul(g)
    assert w["Momentum"] == 0 and abs(sum(w.values()) - 1) < 1e-9


def test_ağirliklar_2022_sonrasini_kullanmaz():
    g = _gruplar({k: 0.005 for k in ud.YENI_GRUPLAR})
    w1, _ = ud.agirliklari_bul(g)
    g2 = g.copy()
    g2.loc["2022":] = -1.0
    w2, _ = ud.agirliklari_bul(g2)
    assert w1 == w2


def test_bilesik_eksik_ayi_dagitir():
    tarih = pd.date_range("2020-01-31", periods=3, freq="ME")
    g = pd.DataFrame({"A": [0.1, np.nan, 0.1], "B": [0.0, 0.2, 0.0]}, index=tarih)
    b = ud.bilesik(g, {"A": 0.5, "B": 0.5})
    assert list(np.round(b, 6)) == [0.05, 0.2, 0.05]


def test_yeni_skor_karari_ve_momentum_riski():
    tarih = pd.date_range("2016-01-31", periods=120, freq="ME")
    yeni = pd.Series(0.01 + 0.001 * np.sin(np.arange(120)), index=tarih)
    bugun = pd.Series(0.0, index=tarih)
    gecti, neden, d = ud.yeni_skor_karari(yeni, bugun)
    assert gecti and d["oos_poz_yil"] == 4
    gecti, neden, _ = ud.yeni_skor_karari(yeni, bugun + 0.02)
    assert not gecti and any("bugünkü" in n for n in neden)
    m = pd.Series(0.01, index=tarih)
    m.iloc[50:53] = -0.2
    r = ud.momentum_riski(m)
    assert r["en_kotu_3ay"] < -0.45 and r["en_buyuk_dusus"] < -0.45 and r["en_kotu_ay"] == "2020-03"


def test_yeni_skor_md_ve_pencere_tablosu():
    f = [a for v in ud.YENI_GRUPLAR.values() for a, d in v if d == "factors"] + [a for _, _, a, d in ud.ESLEME if d == "factors"]
    th = ["low_leverage"] + [a for _, _, a, d in ud.ESLEME if d == "themes"]
    veri = {"factors": _jkp(sorted(set(f)), [0.004] * len(set(f))), "themes": _jkp(sorted(set(th)), [0.0] * len(set(th)), tohum=6)}
    md = ud.yeni_skor_md(veri)
    assert "Yeni ağırlık" in md and "Karar:" in md and "Momentumun payı" in md
    pt = ud.pencere_tablosu(veri)
    assert len(pt) == len(ud.ESLEME) and "2016-2025 (ana) ort" in pt
    assert "2016-2025 (ana)" in ud.pencere_md(pt)
    assert ud.yeni_skor_md({}).startswith("## Yeni skor")
