"""Enflasyon muhasebesi uygulamayan şirketler: rakamlar KAP'taki haliyle (src/nominal.py). Sayılar gerçek: THYAO, 22.12.2026."""
from datetime import datetime

import pandas as pd
import pytest

from src import bilanco, etiketler, nominal, oranlar, sirket_raporu as sr, temel_ozet, tms29

# TÜFE çeyrek sonu endeksi (2026Q3 = 1)
P = {"2023Q3": .38718, "2023Q4": .42571, "2024Q1": .48981, "2024Q2": .53099, "2024Q3": .57836, "2024Q4": .61461,
     "2025Q1": .67642, "2025Q2": .71706, "2025Q3": .77088, "2025Q4": .80452, "2026Q1": .88527, "2026Q2": .94733, "2026Q3": 1.0}
SUTUN = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4", "2024Q3"]
# İş Yatırım'ın verdiği; yıl sonu sütunları büyütülmüş. KAP: 2025 satış 955.472, net 118.208; 2024 745.430, 113.378
SATIS = [981030, 585069, 257961, 1187816.2, 690825, 408036, 176712, 975710.7, 551928]
NET = [80330, 18864, 9915, 146952.9, 81064, 25013, -1818, 148403.1, 88866]
OZK = [1135117, 1018521, 966431, 1132805.8, 843951, 752120, 717436, 889919.9, 618691]


@pytest.fixture(autouse=True)
def tufe():
    tms29.ayarla(P, "deneme")
    yield
    tms29.ayarla(None)


def _thyao(prim=None) -> pd.DataFrame:
    return pd.DataFrame({"Satış Gelirleri": SATIS, "Ana Ortaklık Payları": NET, "Ana Ortaklığa Ait Özkaynaklar": OZK,
                         "Hisse Senedi İhraç Primleri": prim or [43, 43, 43, 53.45, 0, 0, 0, 0, 0]}, index=SUTUN).T


def test_yil_sonu_kap_rakamina_doner_diger_ceyrekler_ayni():
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", _thyao())
    assert df.attrs["nominal"] is True
    assert df.loc["Satış Gelirleri", "2025Q4"] == pytest.approx(955472, rel=5e-4)
    assert df.loc["Ana Ortaklık Payları", "2024Q4"] == pytest.approx(113378, rel=5e-4)
    diger = [c for c in SUTUN if not c.endswith("Q4")]
    assert (df[diger] == _thyao()[diger]).all().all()


def test_enflasyon_muhasebesi_uygulayan_ve_banka_tablosu_buyutulmus_sayilmaz():
    b = nominal.tabloyu_duzelt("BIMAS", "XI_29", _thyao())
    assert not b.attrs.get("nominal") and b.loc["Satış Gelirleri", "2025Q4"] == 1187816.2
    g = nominal.tabloyu_duzelt("GARAN", "UFRS_K", _thyao())
    assert g.attrs["nominal"] and g.loc["Satış Gelirleri", "2025Q4"] == 1187816.2


def test_kaynak_hatasini_duzeltirse_geri_bolme_durur():
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", _thyao(prim=[43, 43, 43, 43, 0, 0, 0, 0, 0]))
    assert df.loc["Satış Gelirleri", "2025Q4"] == 1187816.2


def test_tufe_yoksa_yil_sonu_bos_kalir():
    tms29.ayarla(None)
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", _thyao())
    assert df["2025Q4"].isna().all() and df.loc["Satış Gelirleri", "2025Q3"] == 690825


def test_oranlar_kap_ile_uyumlu():
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", _thyao())
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(df, "sanayi"), "sanayi", 500000.0, "Ulaştırma", nominal=True)
    net = 80330 + 118208 - 81064
    assert h["net_soy"] == pytest.approx(net, rel=1e-3)
    assert h["fk"] == pytest.approx(500000 / net, rel=2e-3)
    assert h["roe"] == pytest.approx(net / ((1135117 + 843951) / 2), rel=2e-3)      # iki özkaynak da defterdeki tutar
    net0 = 81064 + 113378 - 88866
    assert h["net_kar_buyume_reel"] == pytest.approx(net / (net0 / P["2025Q3"]) - 1, abs=2e-3)


def test_tek_ceyrek_duz_farktir():
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", _thyao())
    assert sr.ceyreklestir(list(df.loc["Ana Ortaklık Payları"]), df.columns, True)[0] == 80330 - 18864      # KAP 61.466
    assert bilanco.tek_ceyrek(bilanco.kalem(df, "satis"))["2026Q3"] == 981030 - 585069
    assert temel_ozet._son12(df, ("Ana Ortaklık Payları",)) == pytest.approx(80330 + 118208 - 81064, rel=1e-3)
    assert tms29.tek_ceyrek({"2026Q3": 80330, "2026Q2": 18864}, 2026, 3) != 80330 - 18864                   # işaretsizde eskisi


def test_etiket_reel_kar_ayni_rakamlarla():
    v = {"net": dict(zip(SUTUN, NET)), "_grup": "XI_29", "_cekim": {q: "2026-12-22" for q in SUTUN}}
    beklenen = (80330 + 118208 - 81064) / ((81064 + 113378 - 88866) / P["2025Q3"]) - 1
    assert etiketler.reel_kar_degisim(v, 2026, 3, "THYAO") == pytest.approx(beklenen, abs=2e-3)
    assert etiketler.reel_kar_degisim(v, 2026, 3) != pytest.approx(beklenen, abs=2e-2)                       # kodsuz: eski yol


def test_buyutulmemis_yil_sonuna_dokunulmaz(monkeypatch):
    monkeypatch.setattr(nominal, "_ayar", lambda yol: {"kodlar": ["YENIH"], "yil_sonu_buyutulmemis": {"YENIH": [2024]}})
    df = nominal.yil_sonunu_geri_al("YENIH", _thyao())
    assert nominal.listede_mi("yenih")
    assert df.loc["Satış Gelirleri", "2024Q4"] == 975710.7 and df.loc["Satış Gelirleri", "2025Q4"] < 1e6


def test_gecmis_kayit_duzeltmeyi_bayrak_saymaz(tmp_path, monkeypatch):
    monkeypatch.setattr(bilanco, "ARSIV", tmp_path)
    ham = _thyao()
    ham.index = ["Satış Gelirleri", "Ana Ortaklık Payları", "Ana Ortaklığa Ait Özkaynaklar", "Hisse Senedi İhraç Primleri"]
    bilanco.gecmis_degisiklik("THYAO", ham)
    df = nominal.tabloyu_duzelt("THYAO", "XI_29", ham)
    assert bilanco.gecmis_degisiklik("THYAO", df) is None
    df2 = df.copy()
    df2.loc["Satış Gelirleri", "2025Q3"] *= 1.1
    assert "Geçmiş rakam değişmiş" in bilanco.gecmis_degisiklik("THYAO", df2)


def test_istenecek_donemler_subatta_yil_sonu():
    assert sr.istenecek_donemler(datetime(2027, 1, 4), 5) == [(2026, 9), (2026, 6), (2026, 3), (2025, 12), (2025, 9)]
    assert sr.istenecek_donemler(datetime(2027, 2, 1), 2) == [(2026, 12), (2026, 9)]
    from borsapy._providers.isyatirim import get_isyatirim_provider
    import borsapy._providers.isyatirim as iy

    class Simdi(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls._an
    p = get_isyatirim_provider()
    eski = iy.datetime
    try:
        iy.datetime = Simdi
        for ay in [1, *range(3, 13)]:      # Şubat dışında borsapy'nin takvimiyle aynı
            Simdi._an = datetime(2027, ay, 15)
            assert [tuple(x) for x in p._get_periods(2027, True, count=5)][:5] == sr.istenecek_donemler(Simdi._an, 5), ay
    finally:
        iy.datetime = eski


def test_listedeki_kodlar():
    assert nominal.nominal_mi("THYAO", "XI_29") and nominal.nominal_mi("KTLEV", "XI_29K")
    assert not nominal.nominal_mi("BIMAS", "XI_29")


def test_hesap_yili_martta_biten_sirket():
    # ARENA: kaynak '2025Q4' sütunu Mart 2026 sonu; 26Q2 etiketi Eylül 2026. KAP özkaynağı 2.080,4, kaynakta 2.350,3
    df = pd.DataFrame({"2026Q2": [1500.0], "2026Q1": [1700.0], "2025Q4": [2350.3], "2025Q3": [2500.0]},
                      index=["Ana Ortaklığa Ait Özkaynaklar"])
    assert nominal.yil_sonunu_geri_al("ARENA", df)["2025Q4"].iloc[0] == pytest.approx(2080.4, rel=5e-4)
