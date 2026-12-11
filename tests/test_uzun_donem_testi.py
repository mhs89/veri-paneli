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
