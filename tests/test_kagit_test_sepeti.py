import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from src import ileri_kayit as ik
from src import kagit_test_sepeti as kts
from src import model_testi as mt

TN = kts.tanim()
IDX = pd.date_range("2025-01-03", periods=110, freq="W-FRI")
T = pd.Timestamp("2027-01-01")
BEKLENEN = [3.24, 3.06, 3.67, 3.98, 3.8, 2.99, 3.03, 3.64]
KOD = [f"H{i:03d}" for i in range(260)]


def _fiyat():
    rng = np.random.default_rng(7)
    r = rng.normal(0.004, 0.04, (len(IDX), len(KOD)))
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=IDX, columns=KOD), pd.Series(np.linspace(100, 140, len(IDX)), index=IDX)


def _evren(**ek):
    rng = np.random.default_rng(3)
    n = len(KOD)
    d = pd.DataFrame({"fk": rng.uniform(3, 40, n), "pddd": rng.uniform(0.4, 6, n), "fd_favok": rng.uniform(2, 20, n), "roe": rng.uniform(-0.1, 0.5, n),
                      "favok_marji": rng.uniform(0, 0.4, n), "net_borc_favok": rng.uniform(-1, 5, n), "nakit_donusumu": rng.uniform(0, 2, n),
                      "cari_oran": rng.uniform(0.6, 2.5, n), "temettu_verimi": rng.uniform(0, 0.08, n), "sektor": [f"S{i % 12}" for i in range(n)],
                      "sektor_grubu": [f"S{i % 12}" for i in range(n)], "veri_durumu": "uyuyor", "kap_bayrak": "", "kap_kar_degisim": rng.uniform(-0.5, 0.5, n)},
                     index=KOD)
    for a, v in ek.items():
        d[a] = v
    return d


@pytest.fixture
def girdi(monkeypatch):
    from src import kap_denetimi
    monkeypatch.setattr(kap_denetimi, "kullanilir_mi", lambda d: d == "uyuyor")
    f, e = _fiyat()
    return f, e, mt.fiyat_olculeri(f, e), pd.Series(1e9, index=KOD)


def _kesit(girdi, ev):
    return kts.kesit(ev, KOD[:250], girdi[2], girdi[3], T, lambda k: 3.0, TN)


def test_secim_zinciri(girdi):
    k = _kesit(girdi, _evren())
    assert len(k) == 100 and int(k["likit30"].sum()) == 30
    x = kts.sec(k, {a: f"S{i % 12}" for i, a in enumerate(KOD)}, TN["kural"])
    assert 0 < len(x) <= 10 and (k.loc[x, "skor"] >= 3.5).all() and not k.loc[x, "bicak"].any()
    assert pd.Series([int(a[1:]) % 12 for a in x]).value_counts().max() <= 2


def test_puan_sabit_kalir(girdi):
    """Canlı puan fonksiyonu yıl içinde değişirse bu satır eskisiyle devam etmeli: bu test o değişikliği yakalar."""
    k = _kesit(girdi, _evren())
    assert [round(float(v), 4) for v in k["skor"].iloc[:8]] == BEKLENEN


def test_zarar_filtresi_ve_testte_olmayan_girdiler_etkisiz(girdi):
    a = _kesit(girdi, _evren())
    b = _kesit(girdi, _evren(faaliyet_kari_son4=[[-1.0]] * len(KOD), altman_z=0.5, yabanci_payi_degisim_1ay=-0.05, hedef_dagilimi=0.9, hedef_revizyon=1))
    pd.testing.assert_frame_equal(a, b)


def test_denetlenmemis_rakam_secilmez(girdi):
    ev = _evren()
    ilk = kts.sec(_kesit(girdi, ev), {}, TN["kural"])[0]
    ev.loc[ilk, "veri_durumu"] = "uyuşmuyor"
    assert ilk not in _kesit(girdi, ev).index
    ev.loc[KOD[:30], "veri_durumu"] = "uyuşmuyor"
    with pytest.raises(RuntimeError):
        _kesit(girdi, ev)


def test_kaynak_bir_olcutu_vermezse_secim_yapilmaz(girdi):
    with pytest.raises(RuntimeError, match="temettu_verimi"):
        _kesit(girdi, _evren().drop(columns="temettu_verimi"))


def test_eksik_fiyat_yeniden_istenir_sessizce_atlanmaz(girdi):
    f = girdi[0]
    tl = f * 0 + 1e9
    ev = pd.DataFrame({"hacim_3a_mn_usd": np.linspace(100, 1, len(KOD))}, index=KOD)
    a, b = f.drop(columns=["H003", "H200"]), tl.drop(columns=["H003", "H200"])
    h = pd.DataFrame({"Close": f["H003"], "Volume": 5.0})
    k, t = kts.fiyat_tamamla(ev, a, b, T, iste={"H003": h, "H200": None}.__getitem__, bekle=0)
    assert k["H003"].equals(f["H003"].rename("H003")) and t.at[T, "H003"] > 0 and "H200" not in k and "H003" not in a
    assert "H003" not in kts.fiyat_tamamla(ev, a, b, T, iste=lambda _: None, bekle=0)[0]       # yeni hisse: havuza girmez
    k, _ = kts.fiyat_tamamla(ev, a, b, T, iste={"H003": h}.__getitem__, bekle=0)               # 130'dan sonrası seçimi durdurmaz
    assert "H003" in k and "H200" not in k
    with pytest.raises(RuntimeError, match="fiyatı alınamadı"):
        kts.fiyat_tamamla(ev, a, b, T, iste={}.__getitem__, bekle=0)
    assert kts.fiyat_tamamla(ev, f, tl, T, iste=None)[0] is f


def _satir(gun, hafta, hisseler=("H000", "H040"), havuz=True):
    s = {"secim": gun, "hafta": hafta, "hisseler": dict.fromkeys(hisseler, 0.1), "fonda": 0.8, "skor": dict.fromkeys(hisseler, 3.7)}
    return {**s, "havuz": {"likit30": KOD[:30], "diger": KOD[30:100]}, "sektor": {k: f"S{i % 12}" for i, k in enumerate(KOD)}} if havuz else s


def test_yarim_yilda_bir_secilir_arada_tasinir(monkeypatch):
    cagri = []
    monkeypatch.setattr(kts, "secim", lambda gun, *a: cagri.append(gun) or _satir(gun.isoformat(), "2027-01-01"))
    ks = []
    for gun in (date(2027, 1, 4), date(2027, 2, 4), date(2027, 7, 5), date(2027, 8, 4)):
        k = {"tarih": gun.isoformat()}
        assert kts.ekle(k, ks, gun, None, None, None)
        assert not kts.ekle(k, ks, gun, None, None, None)      # yazılmış satır değişmez
        ks.append(k)
    assert cagri == [date(2027, 1, 4), date(2027, 7, 5)]
    assert ks[1]["test_sepeti"]["secim"] == "2027-01-04" and "havuz" not in ks[1]["test_sepeti"]


def test_ocak_kacarsa_sonraki_ay_secilir_gecmise_yazilmaz(monkeypatch):
    monkeypatch.setattr(kts, "secim", lambda gun, *a: _satir(gun.isoformat(), "2027-01-01"))
    ks = [{"tarih": "2027-01-04"}]
    assert not kts.ekle(ks[0], [], date(2027, 1, 12), None, None, None)          # 3 günden eski kayıt
    k = {"tarih": "2027-02-04"}
    assert kts.ekle(k, ks, date(2027, 2, 4), None, None, None) and k["test_sepeti"]["secim"] == "2027-02-04"
    aralik = {"tarih": "2026-12-29"}
    assert not kts.ekle(aralik, [], date(2026, 12, 29), None, None, None)        # ilk kayıttan önce yalnız prova
    assert kts.ekle(aralik, [], date(2026, 12, 29), None, None, None, prova=True)


def test_olcum():
    idx = pd.date_range("2027-01-01", periods=40, freq="W-FRI")
    rng = np.random.default_rng(1)
    f = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.03, (40, 100)), axis=0)), index=idx, columns=KOD[:100])
    e = pd.Series(np.linspace(100, 120, 40), index=idx)
    t2 = idx[26].date().isoformat()
    iyi = [list((f.iloc[b] / f.iloc[a]).nlargest(4).index) for a, b in ((0, 26), (26, 39))]
    ks = [{"tarih": "2027-01-04", "listeler": {"Sepet": KOD[:5]}, "test_sepeti": _satir("2027-01-04", "2027-01-01", iyi[0])},
          {"tarih": "2027-02-04", "listeler": {"Sepet": KOD[:5]}, "test_sepeti": _satir("2027-01-04", "2027-01-01", iyi[0], havuz=False)},
          {"tarih": "2027-07-05", "listeler": {"Sepet": KOD[5:9]}, "test_sepeti": _satir("2027-07-05", t2, iyi[1])}]
    d = kts.degerlendir(ks, f, e, date(2027, 10, 4))
    beklenen = np.prod([(f.loc[idx[b], k] / f.loc[idx[a], k]).mean() for k, a, b in ((iyi[0], 0, 26), (iyi[1], 26, 39))]) - 1
    assert d["getiri"] == pytest.approx(beklenen) and d["rastgele_yuzdelik"] == 1.0 and d["kalan_ay"] == 3
    assert d["canli_skor"] == pytest.approx((f.iloc[26, :5] / f.iloc[0, :5]).mean() * (f.iloc[39, 5:9] / f.iloc[26, 5:9]).mean() - 1)
    assert "uygulamanın sepeti" in kts.ozet_satiri(d) and not any(k in kts.ozet_satiri(d) for k in KOD)
    assert kts.hisseleri(ks)[0]["hisseler"][0]["skor"] == 3.7
    bos = kts.degerlendir([], f, e, date(2026, 12, 29))
    assert bos["getiri"] is None and "4 Ocak" in kts.ozet_satiri(bos)


def test_canli_ayarla_ayni_basliyor():
    """Yazıldığı gün canlı ayarın kopyası; kilitli listelerde ve uygulamanın sepetinde yer almaz."""
    from src import temel_skor as ts

    assert set(TN["puan"]["agirliklar"]) == set(ts.kurallari_oku()["agirliklar"])
    assert sum(TN["puan"]["agirliklar"].values()) == pytest.approx(1.0)
    assert TN["ad"] not in ik.LISTELER and TN["ad"] not in ik.IZLEME
    json.dumps(_satir("2027-01-04", "2027-01-01"))
