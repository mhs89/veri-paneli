import numpy as np
import pandas as pd

from src import geri_test as gt
from src import giris_testi as gz

KURAL = {"pozisyon_sayisi": 2, "donem_hafta": 4, "stop_yuzde": None, "komisyon": 0.0, "goreceli_guc_hafta": 26,
         "ortalama_hafta": 40, "inceleme_hafta": 26, "max_tutma_hafta": 52, "dusus_satisi": False,
         "giris": "sonraki_acilis"}
IDX = pd.date_range("2018-01-05", periods=420, freq="W-FRI")


def _df(c):
    return pd.DataFrame({"Open": c, "Low": c * 0.99, "Close": c, "Volume": 1e6}, index=IDX)


def _piyasa():
    # 3 yıl yükseliş, 1 yıl düşüş (kapı kapanır), sonra toparlanma
    g = np.r_[np.full(160, 0.004), np.full(50, -0.008), np.full(210, 0.006)]
    return pd.Series(100 * np.exp(np.cumsum(g)), index=IDX)


def _hisse():
    # Piyasa düşerken yükselmeye başlayan güçlü hisse
    g = np.r_[np.full(160, 0.003), np.full(20, -0.004), np.full(240, 0.01)]
    return _df(100 * np.exp(np.cumsum(g)))


def test_hemen_al_kapali_kapida_alir_teyit_almaz():
    endeks = _piyasa()
    kapali = ~gz.kapi_serisi(endeks)
    ilk_kapali = kapali[kapali & endeks.rolling(40).mean().notna()].index[0]
    k = {**KURAL, "islem_baslangic": ilk_kapali.strftime("%Y-%m-%d")}
    teyit = gt.simule_et({"A": _hisse()}, endeks, {**k, "piyasa_kapisi": "teyit"})
    hemen = gt.simule_et({"A": _hisse()}, endeks, {**k, "piyasa_kapisi": "hemen"})
    ilk = lambda s: min(i.giris_tarihi for i in s.islemler)
    assert ilk(hemen) < ilk(teyit)
    assert all(gz.kapi_serisi(endeks).asof(i.giris_tarihi - pd.Timedelta(days=7)) for i in teyit.islemler)


def test_kademeli_yarim_alir_kapida_tamamlar():
    endeks = _piyasa()
    kapali = ~gz.kapi_serisi(endeks) & endeks.rolling(40).mean().notna()
    k = {**KURAL, "pozisyon_sayisi": 1, "islem_baslangic": kapali[kapali].index[0].strftime("%Y-%m-%d"),
         "piyasa_kapisi": "kademeli", "kademe_orani": 0.5}
    s = gt.simule_et({"A": _hisse()}, endeks, k)
    hemen = gt.simule_et({"A": _hisse()}, endeks, {**k, "piyasa_kapisi": "hemen"})
    assert s.islemler
    # yarım girip sonra tamamladığı için sonuç ikisinin arasında ya da hemen al'a yakın
    assert s.ozsermaye.iloc[-1] > 100_000
    assert s.ozsermaye.iloc[-1] <= hemen.ozsermaye.iloc[-1] * 1.05


def test_kapi_acilislari_dipten_yukselis():
    a = gz.kapi_acilislari(_piyasa())
    assert len(a) == 1
    r = a.iloc[0]
    assert r["Kapı kapandı"] < r["Kapı açıldı"] and r["Dipten açılışa endeks"] > 0


def test_pencere_testi_ve_ozet():
    endeks = _piyasa()
    enf = pd.Series(np.exp(np.arange(len(IDX)) * 0.005), index=IDX)
    fon = pd.Series(np.exp(np.arange(len(IDX)) * 0.006), index=IDX)
    p = gz.pencere_testi({"A": _hisse(), "B": _df(endeks.values)}, endeks, KURAL, None, enf, fon,
                         "2020-06-01", "2025-12-31", adim=8)
    assert set(p["Yol"]) == set(gz.YOLLAR) and set(p["Ufuk"]) == {"6 ay", "12 ay"}
    o = gz.pencere_ozeti(p)
    assert {"Enflasyonu yenen", "Katılım fonunu yenen"} <= set(o.columns)
    assert o["Pencere"].min() > 0


def test_main_rapor_yazar(monkeypatch, tmp_path):
    endeks = _piyasa()
    enf = pd.Series(np.exp(np.arange(len(IDX)) * 0.005), index=IDX)
    fon = pd.Series(np.exp(np.arange(len(IDX)) * 0.006), index=IDX)
    monkeypatch.setattr(gt, "veri_hazirla", lambda kural: ({"A": _hisse()}, endeks,
                        {"BIST 100": endeks, "Katılım fonu (KTV)": fon, "Enflasyon (TÜFE)": enf}, None, enf))
    monkeypatch.setattr(gz, "KOK", tmp_path)
    (tmp_path / "raporlar").mkdir()
    assert gz.main() == 0
    metin = next((tmp_path / "raporlar").glob("giris_testi_*.md")).read_text(encoding="utf-8")
    assert "Teyit bekle" in metin and "Kademeli" in metin and "ne kadar kaçırırım" in metin
