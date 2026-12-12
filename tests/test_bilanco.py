import pandas as pd
import pytest

from src import bilanco


def _df(satirlar):
    kolon = ["2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"]
    return pd.DataFrame({k: v for k, v in zip(kolon, zip(*satirlar.values()))}, index=list(satirlar)).astype(float)


def test_brut_marj_kirilmasi_ve_nakit():
    # Birikimli veri: 2025Q3 9 aylık, 2025Q4 yıllık, 2026Q3 9 aylık. Son çeyrek marjı %10 (önceki %30)
    gelir = _df({"Satış Gelirleri": [300, 400, 100, 200, 300], "BRÜT KAR (ZARAR)": [90, 120, 30, 60, 70],
                 "Sürdürülen Faaliyetler Dönem Karı/Zararı": [10, 10, 10, 10, 10]})
    nakit = _df({"İşletme Faaliyetlerinden Kaynaklanan Net Nakit": [2, 2, 2, 2, 2]})
    bil = _df({"Ana Ortaklığa Ait Özkaynaklar": [200, 200, 200, 200, 200]})
    s = bilanco.kalite_ve_bayraklar(gelir, nakit, bil)
    metin = " ".join(s["kirmizi_bayraklar"])
    assert "Brüt marj" in metin and "nakde" in metin
    assert s["nakit_donusumu"] == 0.2
    assert s["roe_bilanco"] == pytest.approx(10 * 4 / 3 / 200)  # 2026Q3 birikimli -> yıllık


def test_temiz_sirket():
    gelir = _df({"Satış Gelirleri": [300, 400, 100, 200, 300], "Brüt Kar": [90, 120, 30, 60, 90], "Net Dönem Karı": [10] * 5})
    nakit = _df({"İşletme faaliyetlerinden nakit": [12] * 5})
    assert bilanco.kalite_ve_bayraklar(gelir, nakit, None)["kirmizi_bayraklar"] == []


def test_gecmis_degisiklik(tmp_path, monkeypatch):
    monkeypatch.setattr(bilanco, "ARSIV", tmp_path)
    g1 = _df({"Satış Gelirleri": [100] * 5, "Net Dönem Karı": [10] * 5})
    assert bilanco.gecmis_degisiklik("X", g1) is None
    g2 = g1.copy(); g2.loc["Net Dönem Karı", "2026Q1"] = 7
    assert "değişmiş" in bilanco.gecmis_degisiklik("X", g2)


def test_tek_ceyrek(monkeypatch):
    # Enflasyon düzeltmesiz aritmetik: başka testin ya da ağın yüklediği TÜFE endeksi sızmasın
    from src import tms29
    monkeypatch.setattr(tms29, "_ENDEKS", None)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: False)
    s = pd.Series({"2025Q4": 400.0, "2026Q1": 100.0, "2026Q2": 250.0, "2026Q3": 300.0})
    t = bilanco.tek_ceyrek(s)
    assert t["2026Q1"] == 100 and t["2026Q2"] == 150 and t["2026Q3"] == 50
    assert "2025Q4" not in t.index  # 2025Q3 yok, tek çeyrek hesaplanamaz


def test_holding_ve_istirak_bayrak_muaf():
    gelir = _df({"Satış Gelirleri": [300, 400, 100, 200, 300], "BRÜT KAR (ZARAR)": [90, 120, 30, 60, 70],
                 "Sürdürülen Faaliyetler Dönem Karı/Zararı": [10, 10, 10, 10, 10]})
    nakit = _df({"İşletme Faaliyetlerinden Kaynaklanan Net Nakit": [2, 2, 2, 2, 2]})
    assert bilanco.kalite_ve_bayraklar(gelir, nakit, None, finansal=True)["kirmizi_bayraklar"] == []
    # AYGAZ örneği: kârın çoğu özkaynak yöntemiyle değerlenen iştiraklerden
    g2 = pd.concat([gelir, _df({"Özkaynak Yöntemiyle Değerlenen Yatırımların Karlarından Paylar": [8] * 5})])
    s = bilanco.kalite_ve_bayraklar(g2, nakit, None)
    assert s["kirmizi_bayraklar"] == [] and s["bayrak_muaf"]
    assert bilanco.finansal_mi({"sektor_grubu": "Holding ve Yatırım"}) and not bilanco.finansal_mi({"sektor": "Enerji"})


def test_brut_marj_mevsimsellik():
    # Q3 her yıl düşük marjlı (turizm/enerji gibi): geçen yılın Q3'üyle kıyaslanır, bayrak yok
    kolon = ["2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"]
    satis = [100, 200, 300, 400, 100, 200, 300]        # birikimli; her çeyrek 100
    brut = [30, 60, 70, 100, 30, 60, 71]               # Q3 tek çeyrek marjı %10 (2025) ve %11 (2026)
    gelir = pd.DataFrame([satis, brut, [10] * 7], index=["Satış Gelirleri", "Brüt Kar", "Net Dönem Karı"],
                         columns=kolon).astype(float)
    assert not any("Brüt marj" in b for b in bilanco.kalite_ve_bayraklar(gelir, None, None)["kirmizi_bayraklar"])
