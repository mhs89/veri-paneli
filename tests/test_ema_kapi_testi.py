import numpy as np
import pandas as pd

from src import ema_kapi_testi as ek
from src import geri_test as gt


def _seri(degerler, bas="2020-01-01"):
    return pd.Series(np.asarray(degerler, dtype=float), index=pd.bdate_range(bas, periods=len(degerler)))


def test_ema_kapisi_yukseliste_acilir_dususte_kapanir():
    s = _seri(np.r_[np.linspace(100, 60, 120), np.linspace(60, 140, 160), np.linspace(140, 70, 160)])
    k = ek.kapi_ema(s)
    assert not k.iloc[:120].any()            # düşüşte kapalı
    assert k.iloc[200:280].all()             # yükselişte açık
    assert not k.iloc[-40:].any()            # yeniden düşüşte kapandı


def test_ema_kapisi_fiyat_ema50_altina_inince_kapanir():
    s = _seri(np.r_[np.linspace(100, 200, 200), [150] * 3])
    k = ek.kapi_ema(s)
    assert k.iloc[199]
    assert not k.iloc[-1]                    # EMA20 hâlâ EMA50 üstünde ama fiyat EMA50 altında


def test_kapi_40h_ileriye_bakmaz():
    s = _seri(np.r_[np.linspace(100, 50, 300), np.linspace(50, 150, 300)])
    k = ek.kapi_40h(s)
    # Değer yalnızca Cuma (haftanın son günü) değişebilir
    degisim = k[k != k.shift(1)].index[1:]
    assert all(t.weekday() == 4 for t in degisim)


def test_zamanla_maliyet_ve_nakit():
    s = _seri([100, 110, 121, 121])
    kapi = pd.Series([True, True, False, False], index=s.index)
    nakit = pd.Series(0.01, index=s.index)
    d = ek.zamanla(s, kapi, nakit, giris=0.01, cikis=0.0)
    # 1. gün nakit; 2. gün giriş maliyeti + endeks; 3. gün endeks; 4. gün (kapı 3. gün kapandı) nakit
    beklenen = 1.01 * (1.10 * 0.99) * 1.10 * 1.01
    assert abs(d.iloc[-1] - beklenen) < 1e-9


def test_sinyaller_sayar_ve_dipten_olcer():
    s = _seri([100, 80, 90, 100, 95, 90, 100])
    kapi = pd.Series([False, False, True, True, False, False, True], index=s.index)
    t = ek.sinyaller(s, kapi, giris=0, cikis=0)
    assert len(t) == 2
    assert abs(t.loc[0, "Getiri"] - (95 / 90 - 1)) < 1e-12
    assert abs(t.loc[0, "Dipten açılışa"] - (90 / 80 - 1)) < 1e-12
    assert t.loc[1, "Açık kaldı mı"]


def test_rastgele_kapi_ayni_sure_ve_giris_sayisi():
    kapi = _seri([0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 1, 0]).astype(bool)
    for r in ek.rastgele_kapi(kapi, adet=20):
        assert len(r) == len(kapi) and r.sum() == kapi.sum()
        assert (r & ~r.shift(1, fill_value=False)).sum() == (kapi & ~kapi.shift(1, fill_value=False)).sum()


def test_simule_et_dis_kapi_ve_kapaninca_sat():
    t = pd.date_range("2018-01-05", periods=120, freq="W-FRI")
    fiyat = {k: pd.DataFrame({"Open": v, "Low": v, "Close": v}, index=t)
             for k, v in {"A": np.linspace(10, 30, 120), "B": np.linspace(10, 20, 120)}.items()}
    endeks = pd.Series(np.linspace(100, 200, 120), index=t)
    kural = {"pozisyon_sayisi": 2, "donem_hafta": 1, "ortalama_hafta": 10, "goreceli_guc_hafta": 5}
    kapali = pd.Series(False, index=t)
    assert not gt.simule_et(fiyat, endeks, kural, kapi_serisi=kapali).islemler       # kapı hep kapalı: alım yok
    kapi = pd.Series(t < t[60], index=t)
    s = gt.simule_et(fiyat, endeks, {**kural, "kapi_kapaninca_sat": True}, kapi_serisi=kapi)
    assert any(i.neden == "piyasa kapısı kapandı" for i in s.islemler)
    s0 = gt.simule_et(fiyat, endeks, kural)                                     # kapı verilmezse eski davranış
    assert s0.islemler
