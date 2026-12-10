import numpy as np
import pandas as pd

from src import sinyal_testi as st_

KURAL = {"pozisyon_sayisi": 2, "goreceli_guc_hafta": 4, "ortalama_hafta": 4, "likidite_ilk": 3,
         "kayma": 0.0, "komisyon": 0.0, "islem_baslangic": "2020-01-01", "islem_bitis": "2021-12-31"}


def _piyasa(hafta=160, tohum=1):
    """5 hisse: A ve B kalıcı yükseliş (momentum gerçekten işler), C/D/E yatay gürültü; E en az hacimli."""
    rng = np.random.default_rng(tohum)
    idx = pd.date_range("2019-01-04", periods=hafta, freq="W-FRI")
    egim = {"A": 0.02, "B": 0.015, "C": 0.0, "D": 0.0, "E": 0.03}
    hacim = {"A": 3e6, "B": 2e6, "C": 2.5e6, "D": 1.5e6, "E": 1e3}
    fiyatlar = {}
    for k, m in egim.items():
        c = 10 * np.exp(np.cumsum(m + rng.normal(0, 0.01, hafta)))
        fiyatlar[k] = pd.DataFrame({"Open": c, "Close": c, "Low": c * 0.99, "Volume": hacim[k]}, index=idx)
    endeks = pd.Series(100 * np.exp(np.cumsum(0.004 + rng.normal(0, 0.005, hafta))), index=idx)
    enf = pd.Series(np.exp(np.arange(hafta) * 0.005), index=idx)
    return fiyatlar, endeks, enf


def test_secim_likit_evrenden_ve_momentumdan():
    f, e, _ = _piyasa()
    secim, evren = st_.haftalik_secimler(f, e, KURAL)
    assert len(secim) > 50
    assert "E" not in set(secim["kod"])  # hacim ilk 3'te değil: aday olamaz
    assert all("E" not in v for v in evren.values())
    assert set(secim["kod"].value_counts().index[:2]) == {"A", "B"}
    assert secim.groupby("tarih").size().max() <= 2


def test_piyasa_kapisi_kapaliyken_secim_yok():
    f, e, _ = _piyasa()
    dusen = pd.Series(np.linspace(100, 50, len(e)), index=e.index)
    secim, evren = st_.haftalik_secimler(f, dusen, KURAL)
    assert secim.empty and evren  # evren yine kaydedilir


def test_ileri_getiri_ertesi_acilis_ve_kayma():
    idx = pd.date_range("2020-01-03", periods=6, freq="W-FRI")
    acilis = pd.DataFrame({"X": [10, 11, 12, 13, 14, 15.0]}, index=idx)
    kapanis = pd.DataFrame({"X": [10, 11, 12, 13, 14, 16.5]}, index=idx)
    assert st_.ileri_getiri(acilis, kapanis, idx[0], "X", 5) == 16.5 / 11 - 1
    assert abs(st_.ileri_getiri(acilis, kapanis, idx[0], "X", 5, kayma=0.1) - (16.5 / 12.1 - 1)) < 1e-12
    assert st_.ileri_getiri(acilis, kapanis, idx[1], "X", 5) is None  # ufuk verinin dışında


def test_gozlem_ve_ozet_momentum_evreni_gecer():
    f, e, enf = _piyasa()
    oz = st_.calistir(f, e, enf, KURAL, {"Kural": {}})
    o = oz[("Kural", "Tümü", "6 ay")]
    assert o["Hafta"] > 50 and o["Seçim gözlemi"] >= o["Hafta"]
    assert o["Seçilen - evren (ort.)"] > 0
    alt, ust = o["Fark %90 aralığı"]
    assert alt > 0 and ust > alt
    assert any("anlamlı biçimde iyi" in s for s in st_.yorum(oz))
    # dönemlere bölündü: 2019 (örneklem dışı) ve 2020-2021
    donemler = {d for (_, d, _) in oz}
    assert "2020 öncesi (örneklem dışı)" in donemler and "2020-2021 (kuralın seçildiği dönem)" in donemler


def test_blok_bootstrap_kucuk_orneklem_ve_sabit_seri():
    assert all(np.isnan(x) for x in st_.blok_bootstrap(pd.Series([0.1] * 10), np.mean))
    alt, ust = st_.blok_bootstrap(pd.Series([0.05] * 100), np.mean)
    assert abs(alt - 0.05) < 1e-12 and abs(ust - 0.05) < 1e-12


def test_anlamsiz_fark_kanit_yok_der():
    o = {"Seçim gözlemi": 100, "Fark %90 aralığı": (-0.05, 0.08)}
    assert "anlamlı fark yok" in st_.yorum({("K", "Tümü", "6 ay"): o})[0]


def test_rapor_metni():
    f, e, enf = _piyasa()
    oz = st_.calistir(f, e, enf, KURAL, {"Kural": {}})
    md = st_.rapor(oz, 5, e.index[0], e.index[-1], 2, eski_alim=36)
    assert "36 alım gözlemi" in md and "| Kural | Tümü | 6 ay |" in md and "örneklem dışı" in md


# ---------------------------------------------------------------- benzer projelerden adaylar ve kapılar

def test_getiri_matrisi_ileri_getiri_ile_ayni():
    f, e, _ = _piyasa(hafta=80)
    kap = pd.DataFrame({k: v["Close"] for k, v in f.items()})
    ac = pd.DataFrame({k: v["Open"] for k, v in f.items()})
    gm = st_.getiri_matrisi(ac, kap, 26, kayma=0.003)
    for t in [kap.index[0], kap.index[30], kap.index[53]]:
        for k in "AC":
            beklenen = st_.ileri_getiri(ac, kap, t, k, 26, 0.003)
            assert abs(gm.at[t, k] - beklenen) < 1e-12
    assert gm.iloc[-26:].isna().all().all()  # ufuk verinin dışında


def test_yayilim_maliyeti_getiriyi_dusurur():
    f, e, _ = _piyasa(hafta=80)
    kap = pd.DataFrame({k: v["Close"] for k, v in f.items()})
    ac = pd.DataFrame({k: v["Open"] for k, v in f.items()})
    yay = pd.DataFrame(0.02, index=kap.index, columns=kap.columns)
    fark = st_.getiri_matrisi(ac, kap, 26) - st_.getiri_matrisi(ac, kap, 26, yayilim=yay)
    assert (fark.dropna() > 0).all().all()


def test_abdi_ranaldo_sabit_farki_bulur():
    # Gerçek orta fiyat sabitken kapanış alış ya da satış fiyatında: tahmin gerçek farka yakın olmalı
    rng = np.random.default_rng(3)
    n, fark = 400, 0.02
    orta = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    kapanis = orta * (1 + fark / 2 * rng.choice([-1, 1], n))
    g = pd.DataFrame({"High": orta * 1.01, "Low": orta * 0.99, "Close": kapanis},
                     index=pd.bdate_range("2015-01-01", periods=n))
    t = st_.abdi_ranaldo(g).dropna()
    assert 0.01 < t.iloc[-1] < 0.03
    assert st_.abdi_ranaldo(pd.DataFrame({"Close": [1, 2]})).empty


def test_dusuk_oynaklik_ve_zirveye_yakinlik_secimi():
    rng = np.random.default_rng(5)
    idx = pd.date_range("2019-01-04", periods=120, freq="W-FRI")
    f = {}
    for k, s in {"SAKIN": 0.002, "ORTA": 0.03, "DELI": 0.08}.items():
        c = 10 * np.exp(np.cumsum(0.003 + rng.normal(0, s, 120)))
        f[k] = pd.DataFrame({"Open": c, "Close": c, "Volume": 1e6}, index=idx)
    e = pd.Series(np.linspace(100, 200, 120), index=idx)
    k = {**KURAL, "pozisyon_sayisi": 1, "likidite_ilk": 3}
    sec, _ = st_.haftalik_secimler(f, e, {**k, "secim": "dusuk_oynaklik"})
    assert sec["kod"].value_counts().index[0] == "SAKIN"
    c = np.r_[np.linspace(10, 20, 60), np.linspace(20, 10, 60)]
    f2 = {"ZIRVE": pd.DataFrame({"Open": np.linspace(10, 30, 120), "Close": np.linspace(10, 30, 120), "Volume": 1e6}, index=idx),
          "DUSEN": pd.DataFrame({"Open": c, "Close": c, "Volume": 1e6}, index=idx)}
    sec2, _ = st_.haftalik_secimler(f2, e, {**k, "likidite_ilk": 2, "secim": "zirveye_yakinlik"})
    assert set(sec2[sec2["tarih"] > idx[70]]["kod"]) == {"ZIRVE"}


def test_sok_kapisi_kur_sicramasinda_kapanir():
    idx = pd.date_range("2019-01-04", periods=120, freq="W-FRI")
    e = pd.Series(np.linspace(100, 200, 120), index=idx)
    ort = e.rolling(4).mean()
    kur = pd.Series(5.0, index=idx)
    kur.iloc[80:] = 6.0  # +%20 sıçrama
    k = st_.kapi_serisi(e, ort, {"kur_hafta": 4, "kur_esik": 0.10, "oynaklik_yuzdelik": 0.99}, kur)
    assert k.iloc[70] and not k.iloc[81] and k.iloc[90]
    assert st_.kapi_serisi(e, ort).iloc[81]  # şok kapısı yokken açık


def test_kilitli_donem_ozetlere_girmez_ve_cikis_kilitten_once():
    f, e, enf = _piyasa(hafta=160)
    kilit = pd.Timestamp("2021-06-01")
    sakla = {}
    st_.calistir(f, e, enf, KURAL, {"Kural": {}}, kilit=kilit, gozlem_sakla=sakla)
    o = sakla["Kural"]
    bitis = o["tarih"] + pd.to_timedelta(o["ufuk"].map(st_.UFUKLAR) * 7, unit="D")
    assert (bitis < kilit).all() and len(o)


def test_kapilar_guclu_kural_gecer_rastgele_kural_gecmez(tmp_path, monkeypatch):
    from src import dogruluk as dg
    monkeypatch.setattr(dg, "DENEME_KAYDI", tmp_path / "d.csv")
    f, e, enf = _piyasa(hafta=400)
    sakla = {}
    st_.calistir(f, e, enf, {**KURAL, "islem_bitis": "2030-01-01", "pozisyon_sayisi": 1}, {"Kural": {}},
                 gozlem_sakla=sakla)
    k = st_.kapilar(sakla["Kural"], "Kural", 1, deneme=1, kaydet=True)
    assert k["6 ay"]["yuzdelik"] >= 0.9 and k["dsr"]["gozlem"] >= 10
    assert (tmp_path / "d.csv").exists()
    md = "\n".join(st_.kapilar_md("Kural", k))
    assert "Kural" in md and "sonuç" in md
    # rastgele seçim: evrenden ayırt edilemez
    obs = sakla["Kural"].copy()
    rng = np.random.default_rng(0)
    obs["secim"] = [float(rng.choice(g)) if len(g) else np.nan for g in obs["evren_getiriler"]]
    assert not st_.kapilar(obs, "Rastgele", 1, deneme=50)["gecti"]


def test_ortusmeyen_aralik():
    idx = pd.date_range("2020-01-03", periods=100, freq="W-FRI")
    obs = pd.DataFrame({"tarih": idx, "ufuk": "6 ay", "secim_n": 1, "secim": 0.1, "enf": 0.05})
    o = st_.ortusmeyen(obs)
    assert len(o) == 4 and (o["tarih"].diff().dropna().dt.days >= 182).all()


def test_sok_analizi_metni():
    f, e, enf = _piyasa(hafta=200)
    sakla = {}
    st_.calistir(f, e, enf, {**KURAL, "islem_bitis": "2030-01-01"}, {"Sizin kurallar": {}}, gozlem_sakla=sakla)
    acik = pd.Series(True, index=e.index)
    sok = acik.copy()
    sok.iloc[::3] = False
    s = st_.sok_analizi(sakla["Sizin kurallar"], acik, sok)
    assert len(s) == 2 and all("hafta" in x for x in s)


def test_uzun_tarihce_iki_parca_ve_eski_parca_hatasi():
    class Sahte:
        def __init__(self, eski_hata=False):
            self.eski_hata, self.cagri = eski_hata, []

        def history(self, start=None, end=None, interval="1d"):
            self.cagri.append((start, end))
            if end and self.eski_hata:
                raise RuntimeError("yok")
            idx = pd.bdate_range(start, end or "2013-01-31")
            return pd.DataFrame({"Close": 1.0}, index=idx)

    n = Sahte()
    df = st_.uzun_tarihce(n, "2008-01-01")
    assert len(n.cagri) == 2 and df.index[0] == pd.Timestamp("2008-01-01") and df.index.is_unique
    df2 = st_.uzun_tarihce(Sahte(eski_hata=True), "2008-01-01")
    assert df2.index[0] >= pd.Timestamp("2010-01-01")
    n3 = Sahte()
    st_.uzun_tarihce(n3, "2012-01-01")
    assert len(n3.cagri) == 1


def test_borsadan_cikan_pay_ayrilis_kaybiyla_degerlenir():
    idx = pd.date_range("2020-01-03", periods=10, freq="W-FRI")
    kap = pd.DataFrame({"X": [10.0] * 5 + [np.nan] * 5, "Y": 10.0}, index=idx)
    gm = st_.getiri_matrisi(kap, kap, 4, cikislar={"X": idx[4]})
    assert abs(gm.at[idx[0], "X"] - 0.0) < 1e-12        # çıkış haftası (idx[4]) son işlemle aynı: kayıp yok
    assert abs(gm.at[idx[1], "X"] - (-0.30)) < 1e-12    # çıkış günü son işlemden sonra: %30 kayıp
    assert abs(gm.at[idx[1], "Y"]) < 1e-12


def test_cikanlar_bulten_arsivinden_eklenir(monkeypatch):
    gunler = pd.bdate_range("2016-01-01", "2017-06-30")
    arsiv = pd.concat([
        pd.DataFrame({"tarih": gunler, "kod": "KALAN", "kapanis": 10.0, "tutar": 1e6}),
        pd.DataFrame({"tarih": gunler[:200], "kod": "CIKAN", "kapanis": 5.0, "tutar": 1e6}),
    ])
    monkeypatch.setattr(st_, "CIKISLAR", {})
    f = {"KALAN": pd.DataFrame({"Close": [1.0]})}
    ek = st_.fiyatlar_ekle_cikanlar(f, arsiv)
    assert ek == ["CIKAN"] and "CIKAN" in f and st_.CIKISLAR["CIKAN"] == gunler[199]
    assert st_.fiyatlar_ekle_cikanlar({}, pd.DataFrame()) == []


def test_uygulama_secimi_puan_ve_bolum():
    kodlar = [f"H{i}" for i in range(40)]
    mom = pd.Series(np.arange(40, dtype=float), index=kodlar)          # H39 en güçlü
    tem = pd.Series(np.nan, index=kodlar)
    esas = pd.Series(np.nan, index=kodlar)
    uygun = pd.Series(True, index=kodlar)
    hacim = pd.Series(np.arange(40, 0, -1, dtype=float), index=kodlar)  # H0..H29 en likit 30
    sec = st_.uygulama_secimi(mom, tem, esas, uygun, hacim)
    assert len(sec) == 10
    assert sec[:6] == ["H29", "H28", "H27", "H26", "H25", "H24"] and set(sec[6:]) == {"H39", "H38", "H37", "H36"}


def test_temettu_verimi_son_52_hafta():
    idx = pd.date_range("2020-01-03", periods=80, freq="W-FRI")
    kap = pd.DataFrame({"A": 10.0, "B": 10.0}, index=idx)
    tv = st_.temettu_verimi({"A": pd.Series([1.0], index=[idx[5]])}, kap)
    assert tv.at[idx[4], "A"] == 0 and abs(tv.at[idx[5], "A"] - 0.1) < 1e-12 and tv.at[idx[60], "A"] == 0
    assert tv["B"].isna().all()


def test_uygulama_senaryosu_kapisiz_calisir():
    f, e, enf = _piyasa(hafta=160)
    dusen = pd.Series(np.linspace(100, 50, len(e)), index=e.index)
    k = {**KURAL, "likidite_ilk": 5, "secim": "uygulama", "kapi_yok": True, "uygulama_bolum": (1, 1),
         "_uygulama": {"temettu": {}, "esas": None}}
    sec, _ = st_.haftalik_secimler(f, dusen, k)
    assert len(sec) and sec.groupby("tarih").size().max() == 2  # düşen piyasada da seçer (kapı yok)


def test_uygulama_verisi_aglarsiz(monkeypatch):
    from src import fikir_testi, temel_test, tms29
    f, e, _ = _piyasa(hafta=160)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: None)
    monkeypatch.setattr(fikir_testi, "_temettuler", lambda kodlar: {})
    monkeypatch.setattr(temel_test, "mali_veri", lambda k, q: {})
    monkeypatch.setattr(temel_test, "gostergeler", lambda v, y, c, p: {"esas_faaliyet_payi": 0.8})
    u = st_.uygulama_verisi(f, e.index, likidite_ilk=3, esas_bas=(2019, 1))
    assert u["esas_hisse"] >= 3 and (u["esas"].dropna(how="all") == 0.8).all().all()


def test_sektor_momentumu_ve_rejim_tablosu():
    f, e, enf = _piyasa(hafta=200)
    kap = pd.DataFrame({k: v["Close"] for k, v in f.items()})
    gg = kap.pct_change(26)
    sm = st_.sektor_momentumu(gg, {"A": "X", "B": "X", "C": "X", "D": "Y"})
    assert (sm["A"].dropna() == sm["B"].dropna()).all() and sm["D"].isna().all()
    sakla = {}
    st_.calistir(f, e, enf, {**KURAL, "islem_bitis": "2030-01-01", "pozisyon_sayisi": 1}, {"K": {}}, gozlem_sakla=sakla)
    rj = {"Trend": pd.Series(True, index=e.index), "Yok": None}
    md = st_.rejim_tablosu(sakla, {"K": {"pozisyon_sayisi": 1}}, rj)
    assert "Trend: evet" in md and "| K |" in md and "Yok" not in md


def test_ust_sektorler_ve_puan_secimi():
    idx = pd.date_range("2020-01-03", periods=3, freq="W-FRI")
    kodlar = [f"H{i}" for i in range(9)]
    harita = {k: ("X" if i < 3 else "Y" if i < 6 else "Z") for i, k in enumerate(kodlar)}
    sek = pd.DataFrame([[3, 3, 3, 1, 1, 1, 2, 2, 2]] * 3, index=idx, columns=kodlar, dtype=float)
    oz = {"_harita": harita, "sektor": sek, "momentum": sek * 0 + np.arange(9)}
    assert set(st_.ust_sektorler(oz, idx[0], kodlar, 1)) == {"H0", "H1", "H2"}
    uygun = pd.Series(True, index=kodlar)
    sec = st_.puan_secimi(oz, idx[0], uygun, None, {"bilesenler": ["momentum"], "pozisyon_sayisi": 2,
                                                    "filtreler": {"ust_sektor": 2}})
    assert sec == ["H8", "H7"]  # en güçlü iki sektör X ve Z; puanı en yüksek ikisi Z'den


def test_tam_seri_kisa_geleni_yeniden_ister(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    cagri = []

    def getir():
        cagri.append(1)
        bas = "2012-06-01" if len(cagri) == 1 else "2005-01-01"
        return pd.Series(1.0, index=pd.date_range(bas, periods=10, freq="W-FRI"))
    s = st_.tam_seri(getir, "2005-01-01", "X")
    assert len(cagri) == 2 and s.index.min().year == 2005
