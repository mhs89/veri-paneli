from datetime import date

import pandas as pd

from src import canli_takip as ct


def test_dondur_haftada_bir(tmp_path):
    df = pd.DataFrame({"kod": ["A", "B"], "bolum": ["BIST 100"] * 2, "skor": [4.1, 3.9], "kapanis": [10.0, 20.0]})
    assert ct.dondur(df, date(2026, 12, 7), tmp_path) is not None
    assert ct.dondur(df, date(2026, 12, 9), tmp_path) is None          # aynı hafta: değişmez
    assert ct.dondur(df, date(2026, 12, 14), tmp_path) is not None
    assert len(ct.listeler(tmp_path)) == 2


def test_degerlendir_ve_rapor():
    idx = pd.date_range("2025-01-01", "2026-03-01", freq="D")
    fiyat = {"A": pd.Series(10.0, idx), "B": pd.Series(20.0, idx)}
    fiyat["A"].loc["2025-07-01":] = 13.0
    endeks = pd.Series(100.0, idx)
    liste = pd.DataFrame({"kod": ["A", "B"], "kapanis": [10.0, 20.0]})
    s = ct.degerlendir(liste, date(2025, 1, 2), fiyat, endeks, lambda a, b: 0.1, date(2026, 3, 1))
    assert abs(s["6 ay"]["getiri"] - 0.15) < 1e-9 and s["12 ay"]["tufe"] == 0.1
    yeni = ct.degerlendir(liste, date(2026, 2, 1), fiyat, endeks, lambda a, b: 0.01, date(2026, 3, 1))
    assert yeni["6 ay"] is None
    m = ct.rapor([s, yeni], date(2026, 3, 1))
    assert "bekleniyor" in m and "enflasyonu yendi" in m


def test_bicak_ayir_etiket_sutunu_ve_yedek():
    import pandas as pd
    from src import canli_takip as ct

    df = pd.DataFrame({"kod": ["MAVI", "ASELS", "BIMAS"], "skor": [3.7, 3.9, 3.6],
                       "etiket": ["Düşen bıçak, Değer tuzağı", "Potansiyelli", None]})
    kalan, cikan = ct.bicak_ayir(df, lambda k: "Düşen bıçak" if k == "BIMAS" else "İzlemede")
    assert list(cikan["kod"]) == ["MAVI", "BIMAS"]
    assert list(kalan["kod"]) == ["ASELS"]
    # etiket bulunamazsa hisse listede kalır
    kalan, cikan = ct.bicak_ayir(df.drop(columns="etiket"), lambda k: 1 / 0)
    assert len(kalan) == 3 and cikan.empty


def test_m1_kiyas_karar_ve_pencere():
    import pandas as pd
    from src import m1_kiyas as mk

    a = pd.Series([0.1, 0.2, 0.3, 0.4, 0.5])
    b = pd.Series([0.2, 0.1, 0.2, 0.3, 0.6])
    assert mk.pencere_payi(a, b) == 0.6
    ok, m = mk.karar({"yillik": 0.5, "dusus": -0.30}, {"yillik": 0.4, "dusus": -0.35}, 0.6)
    assert ok and len(m) == 3
    ok, _ = mk.karar({"yillik": 0.5, "dusus": -0.40}, {"yillik": 0.4, "dusus": -0.35}, 0.9)
    assert not ok
    ok, _ = mk.karar({"yillik": 0.5, "dusus": -0.30}, {"yillik": 0.4, "dusus": -0.35}, 0.59)
    assert not ok


def test_takip_secimi_esik_bicak_ve_sira(tmp_path, monkeypatch):
    from src import sirket_raporu as sr
    monkeypatch.setattr(sr, "ayarlari_oku", lambda: {"kriter_karari": {"uygun_skor": 3.5}})
    pd.DataFrame({"kod": ["eski"], "skor": [5.0]}).to_csv(tmp_path / "liste_2026-12-01.csv", index=False)
    pd.DataFrame({"kod": ["aaa", "bbb", "ccc", "ddd"], "skor": [3.6, 4.4, 3.0, 4.0],
                  "etiket": ["Potansiyelli", "İzlemede", "Potansiyelli", "Düşen bıçak"]}
                 ).to_csv(tmp_path / "liste_2026-12-08.csv", index=False)
    t, kalan, cikan = ct.takip_secimi(klasor=tmp_path)
    assert t == date(2026, 12, 8)
    assert list(kalan["kod"]) == ["BBB", "AAA"]          # eşik altı CCC yok, skora göre sıralı
    assert list(cikan["kod"]) == ["DDD"]
    t, kalan, cikan = ct.takip_secimi(klasor=tmp_path / "yok")
    assert t is None and kalan.empty


def test_canli_secim_haftalik_kurallarla():
    # BIST 100'den ilk 2, dışından ilk 1; tedbirli ve spekülatif elenir; eşik altı ve düşen bıçak ayrılır
    df = pd.DataFrame({
        "kod": ["a", "b", "c", "d", "e", "f", "g"],
        "bolum": ["BIST 100"] * 4 + ["BIST 100 dışı"] * 3,
        "skor": [4.5, 4.2, 3.9, 3.0, 3.8, 3.6, 3.4],
        "kapanis": [1.0] * 7,
        "tedbir": [False, True, False, False, False, False, False],
        "spekulatif": [False, False, False, False, True, False, False],
        "etiket": ["Spekülatif / sert hareketli"] + [""] * 6,
    })
    kalan, cikan = ct.canli_secim(df, lambda k: "Düşen bıçak" if k == "C" else "İzlemede", esik=3.5,
                                  ayar={"rapor_ilk": 2, "disi_rapor_ilk": 1})
    assert list(kalan["kod"]) == ["A", "F"]       # B tedbirli, E spekülatif, D ilk 2'de değil
    assert list(cikan["kod"]) == ["C"]


def test_canli_kaydet_ve_oku(tmp_path):
    from datetime import datetime, timezone

    yol = tmp_path / "canli.json"
    assert ct.canli_oku(yol) is None
    kalan = pd.DataFrame({"kod": ["A"], "skor": [4.0], "bolum": ["BIST 100"]})
    ct.canli_kaydet(kalan, kalan.iloc[0:0], datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc), yol)
    v = ct.canli_oku(yol)
    assert v["kalan"][0]["kod"] == "A" and v["cikan"] == [] and v["zaman"].startswith("2026-12-12T15:00")
