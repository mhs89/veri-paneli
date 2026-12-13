import json
from datetime import date

import numpy as np
import pandas as pd

from src import dusus_dayanim as dd
from src import ileri_kayit as ik


def _endeks(degerler, bas="2026-01-02"):
    return pd.Series(degerler, index=pd.date_range(bas, periods=len(degerler), freq="W-FRI"), dtype=float)


def test_tara_tamamlanan_ve_suren():
    # 100 -> 80 (düşüş) -> 90 (dipten %12,5: tetik) -> 110 -> 90 (süren düşüş, %18)
    don, a = dd.tara(_endeks([100, 95, 84, 80, 85, 90, 100, 110, 100, 90]))
    assert len(don) == 1 and don[0]["dip"] == pd.Timestamp("2026-01-23") and don[0]["sinyal"] == pd.Timestamp("2026-02-06")
    assert abs(don[0]["derinlik"] + 0.2) < 1e-9
    assert a["icinde"] and a["zirve_deger"] == 110 and a["dip_deger"] == 90


def test_durum_suren_ve_tamamlanan():
    v = dd.durum(_endeks([100, 110, 90, 92]))
    d = v["donem"]
    assert d["suren"] and d["sinyal"] is None and abs(d["toparlanma_esigi"] - 99) < 1e-9
    assert abs(d["esige_kalan"] - (99 / 92 - 1)) < 1e-9 and "zirve" not in v
    v = dd.durum(_endeks([100, 80, 90, 95]))
    d = v["donem"]
    assert not d["suren"] and d["sinyal"] == "2026-01-16" and d["tutuluyor"]
    assert abs(v["zirve"]["dusus_esigi"] - 0.85 * 95) < 1e-9
    assert dd.durum(_endeks([100, 101, 102]))["donem"] is None


def _veri(n=12):
    idx = pd.date_range("2026-01-02", periods=8, freq="W-FRI")
    endeks = pd.Series([100, 100, 100, 100, 100, 80, 90, 95], index=idx, dtype=float)
    kodlar = [f"H{i:02d}" for i in range(n)]
    # H00 en az düşen ... zirve haftası 2026-01-30 (5. hafta), dip 2026-02-06
    kap = pd.DataFrame({k: [10] * 5 + [10 * (1 - 0.02 * i)] + [10] * 2 for i, k in enumerate(kodlar)}, index=idx)
    tutar = pd.DataFrame({k: [1e6 * (n - i)] * 8 for i, k in enumerate(kodlar)}, index=idx)
    spek = pd.DataFrame(False, index=idx, columns=kodlar)
    return endeks, kap, tutar, spek


def test_uret_ve_ileri_kayit(tmp_path):
    endeks, kap, tutar, spek = _veri()
    spek.loc[:, "H01"] = True
    v = dd.uret(endeks, kap, tutar, spek)
    assert v["donem"]["sinyal"] == "2026-02-13" and "H01" not in v["evren"]
    sec = [h["kod"] for h in v["hisseler"] if h["secili"]]
    assert sec[0] == "H00" and len(sec) == 10 and "H11" not in sec
    assert abs(v["hisseler"][0]["goreceli"] - 0.2) < 1e-9 and "sinyalden_beri" in v["hisseler"][0]
    json.dumps(v)
    # izleme başlamadan önceki, tutma süresi bitmiş sinyal kaydedilmez
    v["donem"]["sinyal"], v["donem"]["tutma_bitis"] = "2025-06-06", "2026-06-05"
    assert dd.kayit_ekle(v, tmp_path) is None
    # izleme günü hâlâ tutulan sepet izleme gününden kaydedilir
    v["donem"]["sinyal"], v["donem"]["tutma_bitis"] = "2026-11-13", "2027-11-12"
    assert dd.kayit_ekle(v, tmp_path).name == "dusus_2026-11-13.json"
    assert dd.kayitlar(tmp_path)[0]["izleme_bas"] == "2026-12-13"
    # sonraki sinyal bir kez kaydedilir
    v["donem"]["sinyal"] = "2027-02-12"
    assert dd.kayit_ekle(v, tmp_path).name == "dusus_2027-02-12.json"
    assert dd.kayit_ekle(v, tmp_path) is None
    assert dd.kayitlar(tmp_path)[-1]["hisseler"] == sec and "izleme_bas" not in dd.kayitlar(tmp_path)[-1]


def test_ileri_kayit_y_satiri(tmp_path, monkeypatch):
    idx = pd.date_range("2027-02-12", periods=10, freq="W-FRI")
    kap = pd.DataFrame({"A": np.linspace(10, 12, 10), "B": np.linspace(10, 10, 10)}, index=idx)
    endeks = pd.Series(np.linspace(100, 110, 10), index=idx)
    monkeypatch.setattr(ik, "takip_son", lambda gun: ["B"])
    s = ik.y_satiri(kap, endeks, date(2027, 4, 20), tmp_path)
    assert s["not"] == "Toparlanma sinyali bekleniyor" and s["getiri"] is None
    assert ik.y_hisseleri(tmp_path) == []
    (tmp_path / "dusus_2027-02-12.json").write_text(json.dumps({"sinyal": "2027-02-12", "hisseler": ["A", "B"]}))
    s = ik.y_satiri(kap, endeks, date(2027, 4, 20), tmp_path)
    assert abs(s["getiri"] - 0.1) < 1e-9 and s["canli_skor"] == 0 and abs(s["bist"] - 0.1) < 1e-9
    assert s["kalan_ay"] == 10 and s["baslangic"] == "2027-02-12"
    (tmp_path / "dusus_2027-03-05.json").write_text(json.dumps({"sinyal": "2027-02-12", "izleme_bas": "2027-03-05",
                                                                "hisseler": ["A"]}))
    s = ik.y_satiri(kap, endeks, date(2027, 4, 20), tmp_path)
    assert s["baslangic"] == "2027-03-05" and abs(s["getiri"] - (12 / (10 + 2 * 3 / 9) - 1)) < 1e-9
    assert ik.y_hisseleri(tmp_path)[0]["hisseler"][0]["kod"] == "A"


def test_ekran_metni_ve_tablo():
    import streamlit_app as app

    endeks, kap, tutar, spek = _veri()
    v = dd.uret(endeks, kap, tutar, spek)
    v["tarih"] = "2026-02-27"
    donem, tetik = app.dayananlar_metni(v)
    assert "%-20.0" in donem and "13.02.2026" in donem and "tutar" in tetik
    t = app.dayananlar_tablosu(v)
    assert t.iloc[0]["Hisse"] == "H00" and t.iloc[0][""] == "★" and t.iloc[-1][""] == ""
    assert "Tetikten beri" in t.columns
    v2 = dd.uret(endeks.iloc[:6], kap.iloc[:6], tutar.iloc[:6], spek.iloc[:6])
    donem, tetik = app.dayananlar_metni(v2)
    assert donem.startswith("Süren düşüş") and "88" in tetik
    assert "Tetikten beri" not in app.dayananlar_tablosu(v2).columns
