import numpy as np
import pandas as pd
import pytest

from src import tms29


@pytest.fixture(autouse=True)
def temiz(monkeypatch):
    monkeypatch.setattr(tms29, "BIRIM_MODELI", "kendi")   # kayıt birimi modeli aşağıda ayrıca test edilir
    tms29.ayarla(None)
    tms29.duzeltilmeyen = 0
    yield
    tms29.ayarla(None)


# Her çeyrek %10 enflasyon: çeyrek sonu endeksleri
P = {f"{y}Q{c}": 1.1 ** ((y - 2023) * 4 + c) for y in (2023, 2024, 2025) for c in (1, 2, 3, 4)}


def test_tms29_oncesi_basit_cikarma():
    s = {"2022Q1": 100.0, "2022Q2": 210.0}
    assert tms29.tek_ceyrek(s, 2022, 2, P) == pytest.approx(110.0)


def test_tek_ceyrek_onceki_birikimli_ayni_birime_cevrilir():
    # Her çeyrekte reel 100 satış; rapor kendi dönem sonu TL'siyle yazılıyor.
    birikimli, toplam = {}, 0.0
    for c in (1, 2, 3, 4):
        toplam = toplam * 1.1 + 100 * P[f"2024Q{c}"]          # önceki birikimli yeni birime taşınır
        birikimli[f"2024Q{c}"] = toplam
    for c in (2, 3, 4):
        assert tms29.tek_ceyrek(birikimli, 2024, c, P) == pytest.approx(100 * P[f"2024Q{c}"])
    # Eski (basit) hesap şişkin çıkar
    assert birikimli["2024Q4"] - birikimli["2024Q3"] > 100 * P["2024Q4"] * 1.2


def test_ttm_bilesenler_hedef_birime_cevrilir():
    s = {"2024Q4": 400.0 * P["2024Q4"], "2024Q2": 200.0 * P["2024Q2"], "2025Q2": 200.0 * P["2025Q2"]}
    # Reel olarak her çeyrek 100: son 12 ay = 400 reel, 2025Q2 TL'siyle
    assert tms29.ttm(s, 2025, 2, P) == pytest.approx(400 * P["2025Q2"])


def test_endeks_yoksa_basit_hesap_ve_sayac():
    s = {"2024Q1": 100.0, "2024Q2": 250.0}
    assert tms29.tek_ceyrek(s, 2024, 2) == pytest.approx(150.0)
    assert tms29.duzeltilmeyen == 1
    assert "Uyarı" in tms29.durum_notu()


def test_endeks_var_ama_ceyrek_eksikse_bos():
    tms29.ayarla({"2024Q2": 1.0}, "deneme")
    assert tms29.tek_ceyrek({"2024Q1": 100.0, "2024Q2": 250.0}, 2024, 2) is None
    assert "deneme" in tms29.durum_notu()


def test_ceyrek_endeksi_aylik_orandan():
    aylik = pd.Series([0.01] * 6, index=pd.date_range("2024-01-01", periods=6, freq="MS"))
    p = tms29.ceyrek_endeksi(aylik)
    assert set(p) == {"2024Q1", "2024Q2"}
    assert p["2024Q2"] / p["2024Q1"] == pytest.approx(1.01 ** 3)


def test_yillik_degisimden_yaklasik_endeks():
    yillik = pd.Series({f"{y}Q{c}": 21.0 for y in (2020, 2021) for c in (1, 2, 3, 4)})
    p = tms29.yillik_degisimden_endeks(yillik)
    assert p["2021Q3"] / p["2020Q3"] == pytest.approx(1.21)


def test_temel_test_ttm_duzeltmeyi_kullanir():
    from src import temel_test as tt

    tms29.ayarla(P, "deneme")
    v = {"net": {"2024Q4": 400.0 * P["2024Q4"], "2024Q2": 200.0 * P["2024Q2"], "2025Q2": 200.0 * P["2025Q2"]}}
    assert tt.ttm(v, "net", 2025, 2) == pytest.approx(400 * P["2025Q2"])


def test_bilanco_tek_ceyrek_seri():
    from src import bilanco

    tms29.ayarla(P, "deneme")
    s = pd.Series({"2024Q1": 100.0 * P["2024Q1"], "2024Q2": 100.0 * P["2024Q1"] * 1.1 + 100 * P["2024Q2"]})
    t = bilanco.tek_ceyrek(s)
    assert t["2024Q2"] == pytest.approx(100 * P["2024Q2"])


# ----------------------------------------------------------------- kayıt birimi modeli
def test_son_rapor_tarihi():
    from datetime import date

    assert tms29.son_rapor(date(2026, 12, 9)) == (2026, 3)
    assert tms29.son_rapor(date(2026, 12, 1)) == (2026, 2)
    assert tms29.son_rapor(date(2027, 3, 20)) == (2026, 4)


def test_kayit_birimi_modeli():
    from datetime import date

    g = date(2026, 12, 9)          # son rapor 2026Q3
    k = lambda y, c: tms29.kayit_birimi(y, c, g, "son_rapor")
    assert k(2025, 2) == (2025 + 1, 2)            # gelecek yılın aynı çeyreği açıklanmış
    assert k(2025, 4) == (2026, 3)                # 2026Q4 yok: son raporun birimi
    assert k(2026, 2) == (2026, 2)                # cari yıl kendi biriminde
    assert k(2022, 4) == (2023, 4)                # ilk TMS 29 raporuyla yeniden yazılmış
    assert k(2022, 3) == (2022, 3)                # 2023Q3 nominal: yeniden yazılmamış
    assert tms29.kayit_birimi(2025, 2, g, "kendi") == (2025, 2)


def test_yeniden_yazilmis_rakam_kendi_birimine_doner(monkeypatch):
    from datetime import date

    monkeypatch.setattr(tms29, "BIRIM_MODELI", "son_rapor")
    tms29.ayarla(P, "deneme")
    # 2024Q2 satışı reel 200; kaynak onu 2025Q2 TL'siyle veriyor (çekim 2025-12-01, son rapor 2025Q3)
    seri = {"2024Q2": 200 * P["2025Q2"], "2024Q1": 100 * P["2025Q1"], "_cekim": "2025-12-01"}
    assert tms29.kendi_biriminde(seri, 2024, 2) == pytest.approx(200 * P["2024Q2"])
    # Tek çeyrek 2024Q2 = reel 100, 2024Q2 sonu TL'siyle
    assert tms29.tek_ceyrek(seri, 2024, 2) == pytest.approx(100 * P["2024Q2"])
    # Çekim tarihi parametresi seriyi geçersiz kılmaz; seri yoksa parametre kullanılır
    s2 = {k: v for k, v in seri.items() if k != "_cekim"}
    assert tms29.tek_ceyrek(s2, 2024, 2, cekim=date(2025, 12, 1)) == pytest.approx(100 * P["2024Q2"])


def test_birim_kesfi_dogru_modeli_bulur():
    from datetime import date

    from src import birim_kesfi as bk

    cekim = date(2026, 12, 9)
    rng = np.random.default_rng(0)
    p = {f"{y}Q{c}": 1.08 ** ((y - 2019) * 4 + c) for y in range(2019, 2027) for c in (1, 2, 3, 4)}
    seriler = []
    for _ in range(60):
        taban = rng.uniform(50, 150)
        s = {}
        for y in range(2019, 2027):
            for c in (1, 2, 3, 4):
                if (y, c) > (2026, 3):
                    continue
                reel = taban * c * 1.02 ** (y - 2019)                 # birikimli, reel %2 büyüme
                birim = tms29.kayit_birimi(y, c, cekim, "son_rapor")
                s[f"{y}Q{c}"] = reel * p[f"{birim[0]}Q{birim[1]}"]   # kaynak "son_rapor" kuralıyla yazmış
        seriler.append(s)
    tablo, puanlar, en_iyi = bk.karsilastir(seriler, p, cekim)
    assert en_iyi == "son_rapor"
    assert tablo["son_rapor"].dropna().between(1.01, 1.03).all()
    assert "son_rapor" in bk.rapor(tablo, puanlar, en_iyi, "deneme", 60, cekim)
