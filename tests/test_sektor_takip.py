from datetime import date

import numpy as np
import pandas as pd

from src import sektor_takip as st


def _kapanis(gun=400, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-01", periods=gun)
    kod = [f"{s}{i}" for s in "ABCDE" for i in range(3)]
    g = pd.DataFrame(rng.normal(0, 0.01, (gun, len(kod))), index=idx, columns=kod)
    g[["A0", "A1", "A2"]] += 0.004
    harita = {k: k[0] for k in kod}
    return 100 * (1 + g).cumprod(), harita


def test_secim_en_guclu_ilk():
    k, h = _kapanis()
    t = st.secim(k, h)
    assert t.iloc[0]["sektor"] == "A" and list(t["sira"]) == [1, 2, 3, 4, 5]
    assert t.iloc[0]["uyeler"] == "A0;A1;A2"


def test_dondur_hafta_basina_bir_ve_degerlendir(tmp_path):
    k, h = _kapanis()
    bas = k.index[200].date()
    t = st.secim(k[k.index <= pd.Timestamp(bas)], h)
    assert st.dondur(t, k, bas, tmp_path) is not None
    assert st.dondur(t, k, bas, tmp_path) is None   # aynı hafta değiştirilemez
    kay = st.kayitlar(tmp_path)
    assert list(kay) == [bas]
    tablo, fiyat = kay[bas]
    assert len(fiyat) == 15
    son = k.index[-1].date()
    s = st.degerlendir(tablo, fiyat, bas, k, son)
    assert s["13 hafta"] is not None and s["26 hafta"] is not None
    # A sektörü en güçlü ve sonradan da öne çıkıyor
    assert "A" in s["secilen"] and s["26 hafta"]["fazla"] > 0 and 0 <= s["26 hafta"]["yuzdelik"] <= 1
    # henüz dolmayan ufuk boş
    s2 = st.degerlendir(tablo, fiyat, son, k, son)
    assert s2["13 hafta"] is None


def test_degerlendir_eksik_hisse(tmp_path):
    k, h = _kapanis()
    bas = k.index[200].date()
    t = st.secim(k[k.index <= pd.Timestamp(bas)], h)
    st.dondur(t, k, bas, tmp_path)
    tablo, fiyat = st.kayitlar(tmp_path)[bas]
    s = st.degerlendir(tablo, fiyat, bas, k.drop(columns=["E0"]), k.index[-1].date())
    assert s["13 hafta"]["eksik"] == 1


def test_ozet_ve_rapor():
    sonuc = []
    for i in range(30):
        d = date(2026, 1, 2) + pd.Timedelta(weeks=i).to_pytimedelta()
        r = {"fazla": 0.01 if i % 2 else -0.005, "yuzdelik": 0.6, "secilen": 0, "esit": 0, "eksik": 0}
        sonuc.append({"tarih": d, "secilen": ["A", "B", "C"], "bugüne kadar": r, "13 hafta": r,
                      "26 hafta": r if i < 4 else None})
    o = st.ozet(sonuc, "13 hafta", 13)
    assert o["tum"]["gozlem"] == 30 and o["ortusmeyen"]["gozlem"] == 3
    metin = st.rapor(sonuc, date(2026, 12, 10))
    assert "Sektör ileri testi" in metin and "A, B, C" in metin
    assert "Henüz kayıt yok" in st.rapor([], date(2026, 12, 10))


def test_durum_guncelle_gecmisi_korur():
    eski = {"acik_senaryolar": [{"senaryo": "faiz_indirimi", "gecmiste": {"olumlu 13 hafta": {"hukum": "tutmadı"}}}],
            "senaryo_gecmisi": {"kur_sicramasi": {"olumlu 13 hafta": {"hukum": "tuttu"}}}}
    yeni = {"tarih": "2026-12-11", "acik_senaryolar": [{"senaryo": "faiz_indirimi", "gecmiste": {}},
                                                       {"senaryo": "kur_sicramasi", "gecmiste": {}}]}
    d = st.durum_guncelle(eski, yeni, {"hafta": 0})
    assert d["acik_senaryolar"][0]["gecmiste"]["olumlu 13 hafta"]["hukum"] == "tutmadı"
    assert d["acik_senaryolar"][1]["gecmiste"]["olumlu 13 hafta"]["hukum"] == "tuttu"
    assert d["tarih"] == "2026-12-11" and d["ileri_test"] == {"hafta": 0}
