"""Geniş sepet testi: kural, dilimler, sermaye günü ve son 12 ay hesabı (ağsız)."""
import numpy as np
import pandas as pd

from src import adil_test as at
from src import genis_kur as gk
from src import genis_sepet_testi as gs
from src import genis_veri as gv
from src import tms29


def _d(n=40, finans=8):
    rng = np.random.default_rng(1)
    d = pd.DataFrame({"net": rng.uniform(1, 9, n), "oz": rng.uniform(20, 60, n), "pd": rng.uniform(20, 90, n)}, index=[f"H{i:02d}" for i in range(n)])
    d["finans"] = [i < finans for i in range(n)]
    return d


def test_zarar_ve_eksi_ozkaynak_havuza_girmez():
    d = _d()
    d.loc["H00", "net"], d.loc["H01", "oz"] = -1, -5
    p = gs.puanla(d)
    assert "H00" not in p and "H01" not in p and len(p) == 38 and p.between(0, 1).all()


def test_ucuz_ve_karli_en_ustte_ve_finans_ayri():
    d = _d()
    d.loc["H20", ["net", "oz", "pd"]] = [30, 40, 10]
    p = gs.puanla(d)
    assert p.idxmax() == "H20" or p["H20"] == p.max()
    d2 = d.copy()
    d2.loc[d2["finans"], "oz"] *= 10           # finansın özkaynağı değişse de diğerlerinin puanı oynamaz
    assert np.allclose(gs.puanla(d2)[~d["finans"]], p[~d["finans"]])


def test_sektor_siniri_ve_adet():
    p = gs.puanla(_d(60))
    s = {k: "A" if i < 30 else f"S{i % 6}" for i, k in enumerate(p.index)}
    x = gs.sec(p, s, list(p.index))
    assert len(x) == 25 and pd.Series([s[k] for k in x]).value_counts().max() <= 5
    e = gs.sektor_esli(x, list(p.index), s, np.random.default_rng(0))
    assert sorted(s[k] for k in e) == sorted(s[k] for k in x) and len(set(e)) == 25


def test_dilimler_ve_masraf():
    idx = pd.date_range("2016-04-01", "2018-12-28", freq="W-FRI")
    t = at.dengeleme_tarihleri(idx, idx[0], idx[-1], aylar=gv.AYLAR)
    d = gs.dilimler(t)
    assert len(d) == 4 and all(x[0] == t[0] for x in d) and all(len({y.month for y in x[1:]}) == 1 for x in d)
    R = pd.DataFrame(0.01, index=idx, columns=["A", "B"])
    n = pd.Series(0.0, index=idx)
    s0 = gs.portfoy(R, {x: ["A", "B"] for x in t}, n, 0.0)
    assert abs(s0.iloc[-1] - 1.01 ** (len(s0) - 1)) < 1e-9
    assert gs.portfoy(R, {x: ["A", "B"] for x in t}, n, 0.009).iloc[-1] < s0.iloc[-1]


def test_karar_basamaklari():
    assert gs.karar(0.96, True) == "CANLIYA ADAY"
    assert gs.karar(0.96, False).startswith("İZLEMEDE") and gs.karar(0.92, True).startswith("İZLEMEDE")
    assert gs.karar(0.899, True) == "ELENDİ"


def _veri(idx, ham, duz, isy):
    v = object.__new__(gk.Veri)
    v.hk, v.duz, v.kodlar = pd.DataFrame({"X": ham}, index=idx), pd.DataFrame({"X": duz}, index=idx), ["X"]
    v.isy, v.kap, v.liste, v.f = {"X": isy}, {}, {}, {"olay": {}, "duz": {}}
    v.adim = v._adimlar()
    return v


def test_sermaye_bolunme_haftasindan_gecerli():
    idx = pd.date_range("2018-01-05", "2018-12-28", freq="W-FRI")
    ham = np.where(idx < "2018-08-03", 10.0, 5.0)
    s = {q: 100.0 for q in ("2017Q4", "2018Q1", "2018Q2")} | {"2018Q3": 200.0, "2018Q4": 200.0}
    v = _veri(idx, ham, np.full(len(idx), 5.0), {"XI_29": {"net": dict(s), "oz": dict(s), "sermaye": s}})
    y = v.sermaye_yolu("X")
    assert y["2018-07-27"] == 100 and y["2018-08-03"] == 200
    assert v.piyasa_degeri("X", idx[0]) == 1000 and v.piyasa_degeri("X", idx[-1]) == 1000


def test_son_12_ay_ve_ara_donem_birimi():
    eski = tms29._ENDEKS
    try:
        tms29.ayarla({f"{y}Q{c}": 1.1 ** ((y - 2020) * 4 + c) for y in range(2020, 2027) for c in range(1, 5)}, "t")
        idx = pd.date_range("2025-01-03", "2025-12-26", freq="W-FRI")
        q = [f"{y}Q{c}" for y in (2023, 2024, 2025) for c in range(1, 5)] + ["2026Q1", "2026Q2", "2026Q3"]
        t = {"net": {x: 100.0 for x in q}, "oz": {x: 1000.0 for x in q}, "sermaye": {x: 1.0 for x in q}}
        v = _veri(idx, np.ones(len(idx)), np.ones(len(idx)), {"XI_29": t})
        net, oz, _ = v.kar_ozkaynak("X", (2025, 2))
        assert oz == 1000.0                                  # ara dönem özkaynağı kaynağın yazdığı gibi
        assert abs(net - (100 / 1.1 ** 4 + 100 / 1.1 ** 2 - 100)) < 1e-6
        net4, oz4, _ = v.kar_ozkaynak("X", (2024, 4))
        assert abs(net4 - 100 / 1.1 ** 4) < 1e-9 and abs(oz4 - 1000 / 1.1 ** 4) < 1e-6
    finally:
        tms29._ENDEKS = eski


def test_yayin_gunu_ayni_gun_sayilmaz():
    l = {"1": [2020, 1, "2020-05-08"], "2": [2019, 4, "2020-03-01"]}
    assert gv.aciklanan(l, pd.Timestamp("2020-05-08")) == (2019, 4)
    assert gv.aciklanan(l, pd.Timestamp("2020-05-15")) == (2020, 1)


def _rapor(bitis, ay, net, oz, net0=None, bil0=None, bil0_tarih=None, sermaye=1e6):
    return {"bicim": "genel", "nitelik": "Konsolide", "bitis": bitis, "ay": ay, "kum": {"net": net}, "kum0": {"net": net0} if net0 is not None else None,
            "bil": {"ozkaynak": oz, "ozkaynak_toplam": oz, "sermaye": sermaye}, "bil0": {"ozkaynak_toplam": bil0} if bil0 else None, "bil0_tarih": bil0_tarih}


def test_kap_son_12_ay_enflasyonlu_ve_duz():
    eski = tms29._ENDEKS
    try:
        tms29.ayarla({f"{y}Q{c}": 1.1 ** ((y - 2020) * 4 + c) for y in range(2020, 2027) for c in range(1, 5)}, "t")
        idx = pd.date_range("2025-01-03", "2025-12-26", freq="W-FRI")
        v = _veri(idx, np.ones(len(idx)), np.ones(len(idx)), {})
        v.kap = {"X|2024Q4": _rapor("2024-12-31", 12, 100, 1000), "X|2025Q2": _rapor("2025-06-30", 6, 70, 1500, 60, 1210, "2024-12-31")}
        net, oz, n = v.kar_ozkaynak("X", (2025, 2))
        assert n == "KAP" and oz == 1500 and abs(net - (70 + 121 - 60)) < 1e-6      # yıl sonu TÜFE ile Haziran TL'sine
        v.kap["X|2025Q2"]["bil0"]["ozkaynak_toplam"] = 1000                          # enflasyon muhasebesi yok: düz toplam
        assert abs(v.kar_ozkaynak("X", (2025, 2))[0] - 110) < 1e-6
        del v.kap["X|2024Q4"]
        assert v.kar_ozkaynak("X", (2025, 2))[0] is None
    finally:
        tms29._ENDEKS = eski


def test_duzeltilmis_fiyat_kaynak_sirasi():
    idx = pd.date_range("2020-01-03", periods=10, freq="W-FRI")
    v = _veri(idx, np.ones(10), np.ones(10), {})
    ham = pd.Series([10, 10, 5, 5, 5, 10, 10, 10, 7, 7.0], index=idx)       # 3. hafta kaçırılmış artırım, 6. hafta gerçek yükseliş
    duz = pd.Series([2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 1.75, 1.75], index=idx)
    v.hk = pd.DataFrame({"X": [10, 10, 5, 5, 5, 10, 10, 10, 10, 10.0]}, index=idx)      # 9. hafta TradingView hatası
    v.f = {"ham": {"X": ham}, "duz": {"X": duz}, "olay": {"X": {"2020-01-15": 2.0}}}
    r = (lambda s: (s / s.shift(1)).round(4).tolist()[1:])(v._duzeltilmis()["X"])
    assert r == [1.0, 1.0, 1.0, 1.0, 2.0, 1.0, 1.0, 1.0, 1.0]


def test_eski_kap_bicimi():
    b = ("Finansal Tablo Niteliği Konsolide Dönem 01.01.2016 - 31.03.2016 01.01.2015 - 31.03.2015 Raporlama Birimi Bin TL Bin TL Ö Z K A Y N A K L A R 27 "
         "9.627.672 9.502.536 ANA ORTAKLIĞA AİT ÖZKAYNAKLAR 27 7.448.224 7.466.335 Ödenmiş Sermaye 1.900.000 1.900.000 Sermaye Düzeltme Farkları 241 241")
    x = gv.eski_sayfa(b)
    assert x["nitelik"] == "Konsolide" and x["bitis"] == "2016-03-31" and x["bil"] == {"ozkaynak": 7448224e3, "ozkaynak_toplam": 9627672e3, "sermaye": 1.9e9}
    k = ("Niteliği Konsolide Dönem 01.01.2016 - 31.03.2016 Raporlama Birimi TL TL SÜRDÜRÜLEN FAALİYETLER DÖNEM KARI/ZARARI 160.677.303 164.122.721 DÖNEM KARI/ZARARI "
         "160.677.303 -164.122.721 Dönem Karı/Zararının Dağılımı 160.677.303 164.122.721 - Kontrol Gücü Olmayan Paylar 27 33.115.010 13.316.013 - Ana Ortaklık Payları ")
    assert gv.eski_sayfa(k + "18,19 127.562.293 150.806.708 Pay Başına Kazanç 36 0,0671")["kum"] == {"net": 127562293.0}
    y = gv.eski_sayfa(k + "Pay Başına Kazanç 36 0,0671 0,07")
    assert y["kum"] == {"net": 160677303.0} and y["kum0"] == {"net": -164122721.0}
    r = gv.eski_rapor({"1": [2016, 1, "2016-05-10"], "2": [2016, 1, "2016-05-10"]}, (2016, 1), {"1": b, "2": k + "1.000 2.000 Pay Başına"}.get)
    assert r["bil0_tarih"] == "2015-12-31" and r["kum"]["net"] == 1000 and r["ay"] == 3
