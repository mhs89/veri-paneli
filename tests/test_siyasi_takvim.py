import numpy as np
import pandas as pd

from src import geri_test as gt
from src import siyasi_takvim as st


def test_olaylar_ve_pencereler():
    o = st.olaylar()
    assert any(x["tur"] == "secim" and x["tarih"] == pd.Timestamp("2023-05-14") for x in o)
    p = st.koruma_pencereleri(30, 30)
    assert (pd.Timestamp("2023-04-14"), pd.Timestamp("2023-06-13")) in p
    assert "Seçim" in st.yaklasan_metni(10000) or "-" in st.yaklasan_metni(10000)


def test_etki_tablosu():
    idx = pd.date_range("2023-01-01", "2023-12-31", freq="D")
    s = pd.Series(np.linspace(100, 200, len(idx)), idx)
    t = st.etki_tablosu({"BIST 100": s}, [{"tarih": pd.Timestamp("2023-05-14"), "tur": "secim", "ad": "Seçim"}])
    assert len(t) == 1 and t.iloc[0]["BIST 100: olay→1 ay"] > 0


def test_koruma_penceresinde_pozisyon_yok():
    idx = pd.date_range("2020-01-03", periods=120, freq="W-FRI")
    endeks = pd.Series([100 * 1.002 ** i for i in range(120)], idx)
    c = pd.Series([10 * 1.01 ** i for i in range(120)], idx)
    fiyatlar = {"A": pd.DataFrame({"Open": c, "Low": c * 0.99, "Close": c}, index=idx)}
    kural = {"pozisyon_sayisi": 1, "donem_hafta": 1, "ortalama_hafta": 10, "goreceli_guc_hafta": 5,
             "koruma_pencereleri": [(idx[60], idx[70])]}
    s = gt.simule_et(fiyatlar, endeks, kural)
    assert any(i.neden == "seçim çevresi koruma" for i in s.islemler)
    assert not any(idx[60] < i.giris_tarihi <= idx[70] for i in s.islemler)
