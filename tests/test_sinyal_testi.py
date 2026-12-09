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
