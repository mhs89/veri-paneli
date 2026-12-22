"""Oranların mali tablodan hesabı (src/oranlar.py), evrene uygulanması ve kaynak denetimi."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from src import akil_sagligi as ak, oranlar, tarama, tms29

DONEMLER = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4", "2024Q3"]


@pytest.fixture(autouse=True)
def tufe():
    """Çeyreklik %5 artan sabit TÜFE endeksi; test sonunda eski hal geri yüklenir."""
    eski = (tms29._ENDEKS, tms29._KAYNAK)
    endeks, seviye = {}, 100.0
    for y in range(2022, 2027):
        for c in range(1, 5):
            endeks[f"{y}Q{c}"] = seviye
            seviye *= 1.05
    tms29.ayarla(endeks, "test")
    yield endeks
    tms29._ENDEKS, tms29._KAYNAK = eski


def _tablo(satirlar: dict[str, list[float]]) -> pd.DataFrame:
    df = pd.DataFrame(satirlar, index=DONEMLER).T
    df.index.name = "Item"
    return df


def _sanayi(**degisen) -> pd.DataFrame:
    # Birikimli gelir: Q3 = 9 aylık. Değerler milyar TL.
    s = {
        "Dönen Varlıklar": [500] * 9,
        "  Nakit ve Nakit Benzerleri": [100] * 9,
        "  Finansal Yatırımlar": [20] * 9,
        "Kısa Vadeli Yükümlülükler": [400] * 9,
        "  Finansal Borçlar": [150] * 9,
        "  Finansal Borçlar ": [250] * 9,      # uzun vadeli (aynı ad ikinci kez)
        "Özkaynaklar": [1100] * 9,
        "  Ana Ortaklığa Ait Özkaynaklar": [1000, 980, 960, 940, 900, 880, 860, 840, 800],
        "Satış Gelirleri": [900, 600, 300, 1000, 750, 500, 250, 800, 600],
        "BRÜT KAR (ZARAR)": [270, 180, 90, 300, 225, 150, 75, 240, 180],
        "Pazarlama, Satış ve Dağıtım Giderleri (-)": [-45, -30, -15, -50, -38, -25, -12, -40, -30],
        "Genel Yönetim Giderleri (-)": [-45, -30, -15, -50, -37, -25, -13, -40, -30],
        "  Yatırım Faaliyetlerinden Gelirler": [80, 80, 0, 0, 0, 0, 0, 0, 0],
        "  Yatırım Faaliyetlerinden Giderler (-)": [0] * 9,
        "SÜRDÜRÜLEN FAALİYETLER VERGİ ÖNCESİ KARI (ZARARI)": [220, 160, 50, 180, 135, 90, 45, 150, 110],
        "DÖNEM KARI (ZARARI)": [176, 128, 40, 144, 108, 72, 36, 120, 88],
        "Ana Ortaklık Payları": [160, 120, 36, 130, 100, 66, 33, 110, 80],
        "Amortisman Giderleri": [60, 40, 20, 80, 60, 40, 20, 70, 50],
        " İşletme Faaliyetlerinden Kaynaklanan Net Nakit": [150, 100, 50, 160, 120, 80, 40, 140, 100],
    }
    s.update(degisen)
    return _tablo(s)


def test_tms29_kayit_birimi_sirketin_son_raporu():
    # Takvime göre 2026Q3 açıklanmış sayılsa da şirketin son raporu 2026Q2 ise geçmiş yıl o raporun TL'sinde
    assert tms29.kayit_birimi(2025, 4, cekim=date(2026, 12, 10)) == (2026, 3)
    assert tms29.kayit_birimi(2025, 4, cekim=date(2026, 12, 10), son=(2026, 2)) == (2026, 2)
    assert tms29.kayit_birimi(2025, 2, son=(2026, 2)) == (2026, 2)
    assert tms29.kayit_birimi(2026, 2, son=(2026, 2)) == (2026, 2)


def test_tablo_turu():
    assert oranlar.tablo_turu(_sanayi(), "XI_29") == "sanayi"
    assert oranlar.tablo_turu(_tablo({"I. MEVDUAT": [1] * 9}), "UFRS") == "banka"
    assert oranlar.tablo_turu(_tablo({"Özsermaye Toplamı": [1] * 9}), "UFRS") == "sigorta"
    assert oranlar.tablo_turu(_tablo({"VI. FİNANSMAN KREDİLERİ": [1] * 9}), "XI_29K") == "finansman"


def test_sanayi_oranlari_tanimlarla_ayni():
    df = _sanayi()
    kal = oranlar.kalemleri_ayikla(df, "sanayi")
    assert kal["fin_borc"]["2026Q3"] == 400           # kısa + uzun vadeli toplanır
    assert kal["fin_yatirim_kv"]["2026Q3"] == 20         # ilk (dönen) finansal yatırımlar
    h = oranlar.hesapla(kal, "sanayi", 1000.0, "Gıda, içecek")
    net = 160 + 130 - 100                                # son 12 ay ana ortaklık kârı (hepsi son rapor TL'sinde)
    assert h["son_ceyrek"] == "2026Q3"
    assert h["fk"] == pytest.approx(1000 / net, abs=0.01)
    assert h["pddd"] == pytest.approx(1.0, abs=0.01)
    satis = 900 + 1000 - 750
    favok = (270 + 300 - 225) - (45 + 50 - 38) - (45 + 50 - 37) + (60 + 80 - 60)
    net_borc = 400 - 100 - 20
    fd = 1000 + net_borc + 100                           # azınlık payları = 1100 − 1000
    assert h["fd_favok"] == pytest.approx(fd / favok, abs=0.01)
    assert h["net_borc_favok"] == pytest.approx(net_borc / favok, abs=0.01)
    assert h["favok_marji"] == pytest.approx(favok / satis, abs=1e-3)
    assert h["net_marj"] == pytest.approx(net / satis, abs=1e-3)
    assert h["cari_oran"] == pytest.approx(500 / 400, abs=0.01)
    # ROE: bir yıl önceki ara dönem bilançosu (2025Q3) kaynakta kendi gününün TL'siyle durur, bugünün TL'sine çevrilir
    assert h["roe"] == pytest.approx(net / ((1000 + 900 * tms29.carpan((2026, 3), (2025, 3))) / 2), abs=1e-3)
    assert oranlar.kayit_birimi("ozkaynak_ana", (2025, 3), (2026, 3)) == (2025, 3)
    assert oranlar.kayit_birimi("ozkaynak_ana", (2025, 4), (2026, 3)) == (2026, 3) == oranlar.kayit_birimi("satis", (2025, 3), (2026, 3))
    # Tek seferlik: yatırım faaliyeti geliri 80 (son 12 ay), %25 vergi, ana ortaklık payı oranında
    oran = net / (176 + 144 - 108)
    duz = net - 80 * 0.75 * oran
    assert h["duz_fk"] == pytest.approx(1000 / duz, abs=0.01)
    assert h["tek_seferlik_pay"] == pytest.approx((net - duz) / net, abs=1e-3)


def test_reel_buyume_tufe_ile_ayni_tl():
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(_sanayi(), "sanayi"), "sanayi", 1000.0)
    satis, satis0 = 900 + 1000 - 750, 750 + 800 - 600
    # Bir yıl önceki SOY'un bileşenleri: 2025Q3 (birim 2026Q3), 2024Q4 (birim 2025Q4), 2024Q3 (birim 2025Q3)
    k4 = 1.05 ** 3            # 2025Q4 -> 2026Q3
    k3 = 1.05 ** 4            # 2025Q3 -> 2026Q3
    satis0_l = 750 + 800 * k4 - 600 * k3
    assert h["satis_buyume_reel"] == pytest.approx(satis / satis0_l - 1, abs=1e-3)
    assert h["satis_buyume_reel"] != pytest.approx(satis / satis0 - 1, abs=1e-3)


def test_reel_buyume_tufe_yoksa_bos():
    tms29.ayarla(None)
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(_sanayi(), "sanayi"), "sanayi", 1000.0)
    assert h["satis_buyume_reel"] is None and h["net_kar_buyume_reel"] is None
    assert "TÜFE yok" in h["oran_notu"]
    assert h["fk"] is not None


def test_finans_kolu_olan_sirkette_favok_oranlari_tanimsiz():
    df = _sanayi(**{"Finans Sektörü Faaliyetlerinden Brüt Kar (Zarar)": [120, 80, 40, 130, 100, 70, 35, 110, 80]})
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(df, "sanayi"), "sanayi", 1000.0, "Holding")
    assert h["fd_favok"] is None and h["net_borc_favok"] is None and h["favok_marji"] is None
    assert h["fk"] is not None and "finans kolu" in h["oran_notu"]


def test_finans_sektorundeki_xi29_sirket():
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(_sanayi(), "sanayi"), "sanayi", 1000.0, "Aracı kurum")
    for k in ("fd_favok", "net_borc_favok", "favok_marji", "net_marj", "cari_oran", "nakit_donusumu"):
        assert h[k] is None
    assert h["fk"] is not None and h["pddd"] is not None and h["roe"] is not None


def test_finansman_sirketi_ktlev_benzeri_sermaye_piyasasi_kari_ayiklanir():
    # KTLEV 2026 ilk yarı: net kârın çoğu sermaye piyasası işlemleri kârı (milyar TL, birikimli)
    s = {
        "VI. FİNANSMAN KREDİLERİ": [0] * 9,
        "Ana Ortaklığa Ait Özkaynaklar": [33.1, 33.1, 20, 15, 8, 5.5, 5, 4.5, 4],
        "Özkaynaklar": [34.4, 34.4, 21, 16, 9, 6.6, 6, 5.5, 5],
        "NET DÖNEM KARI (ZARARI)": [float("nan"), 22.93, 10, 5.0, 4.0, 2.82, 1.2, 3.0, 2.0],
        "   3.5 Sermaye Piyasası İşlemleri Kârı": [float("nan"), 25.85, 12, 0.9, 0.7, 0.58, 0.2, 0.5, 0.4],
        "XII. SÜRDÜRÜLEN FAALİYETLER DÖNEM NET K/Z (X±XI)": [float("nan"), 23.08, 10, 5.1, 4.1, 2.88, 1.2, 3.1, 2.1],
    }
    df = _tablo(s)
    assert oranlar.tablo_turu(df, "XI_29K") == "finansman"
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(df, "finansman"), "finansman", 85.12e9 / 1e9, None)
    assert h["son_ceyrek"] == "2026Q2"                    # 2026Q3 henüz açıklanmamış
    net = 22.93 + 5.0 - 2.82
    assert h["fk"] == pytest.approx(85.12 / net, abs=0.01)
    assert h["duz_fk"] > 2 * h["fk"]                      # kârın çoğu tek seferlik
    assert h["tek_seferlik_pay"] > 0.5
    for k in ("fd_favok", "net_borc_favok", "favok_marji", "cari_oran"):
        assert h[k] is None


def test_banka_roma_rakamli_kalemler():
    s = {"I. MEVDUAT": [1] * 9, "XVI. ÖZKAYNAKLAR": [457] * 9,
         "XXIII. NET DÖNEM KARI/ZARARI (XVII+XXII)": [40, 30, 20, 50, 35, 25, 12, 40, 30],
         "23.1 Grubun Karı/Zararı": [40, 30, 20, 50, 35, 25, 12, 40, 30]}
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(_tablo(s), "banka"), "banka", 280.0, "Banka")
    assert h["son_ceyrek"] == "2026Q3"
    assert h["fk"] == pytest.approx(280 / (40 + 50 - 35), abs=0.01)
    assert h["pddd"] == pytest.approx(280 / 457, abs=0.01)
    assert h["duz_fk"] is None and h["fd_favok"] is None


def test_karsilastir_esik_ve_durum():
    s = {"kod": "KTLEV", "fk": 2.96, "fk_isy": 2.96, "fk_yahoo": 3.99, "pddd": 2.57, "pddd_isy": 2.57,
         "pddd_yahoo": 2.82, "roe": 0.20, "roe_isy": 0.21}
    k = oranlar.karsilastir(s)
    assert k["fark_fk_isy"] == 0 and k["fark_fk_yahoo"] == pytest.approx(0.258, abs=1e-3)
    assert k["kaynak_durumu"] == "Yahoo farklı" and "F/K Yahoo" in k["kaynak_uyarisi"]
    # biri zarar, öteki kâr: tam fark
    assert oranlar.sapma(-5, 10) == 1.0
    # döviz raporlayan şirkette Yahoo karşılaştırılmaz
    k = oranlar.karsilastir({**s, "kod": "THYAO"})
    assert "fark_fk_yahoo" not in k and k["kaynak_durumu"] == "tutarlı"
    assert oranlar.karsilastir({"kod": "X"})["kaynak_durumu"] == "hesaplanamadı"


def _evren():
    return pd.DataFrame({"fk": [2.96, 5.0, 8.0], "pddd": [2.57, 1.0, 1.2], "fd_favok": [0.0, 4.0, 6.0],
                         "roe": [1.48, 0.2, 0.1], "favok_marji": [None, 0.2, 0.1], "net_marj": [None, 0.1, 0.05],
                         "sektor": [None, "Gıda, içecek", "Metal ana"], "sektor_grubu": [None, "Gıda, içecek", "Metal ana"],
                         "bist100": [False, True, True]}, index=pd.Index(["KTLEV", "AAA", "BBB"], name="kod"))


def _hesap():
    return pd.DataFrame({"fk": [2.96, 5.5], "pddd": [2.57, 1.0], "fd_favok": [None, 4.4], "roe": [1.48, 0.2],
                         "favok_marji": [None, 0.21], "net_marj": [None, 0.1], "duz_fk": [8.8, 5.6],
                         "finans_turu": ["finansman", "sanayi"], "son_ceyrek": ["2026Q2", "2026Q3"],
                         "fk_yahoo": [3.99, 5.4], "fark_fk_yahoo": [0.258, 0.02], "kaynak_durumu": ["Yahoo farklı", "tutarlı"],
                         "tek_seferlik_pay": [0.66, 0.02], "tarih": ["2026-12-10", "2026-12-10"]},
                        index=pd.Index(["KTLEV", "AAA"], name="kod"))


def test_evrene_uygula():
    ev = oranlar.evrene_uygula(_evren(), _hesap())
    assert ev.loc["AAA", "fk"] == 5.5 and ev.loc["AAA", "fk_isy"] == 5.0
    assert pd.isna(ev.loc["KTLEV", "fd_favok"]) and ev.loc["KTLEV", "fd_favok_isy"] == 0.0   # finansta tanımsız
    assert ev.loc["BBB", "fk"] == 8.0 and ev.loc["BBB", "oran_kaynak"] == "isy"            # hesap yok: kaynak
    assert ev.loc["AAA", "oran_kaynak"] == "hesap"
    assert ev.loc["KTLEV", "sektor"] == "Finansal kiralama/faktoring"                     # sektörsüz finans şirketi
    assert ev.loc["KTLEV", "duz_fk"] == 8.8
    bos = oranlar.evrene_uygula(_evren(), None)
    assert (bos["oran_kaynak"] == "isy").all() and bos.loc["AAA", "fk"] == 5.0


def test_kaydet_oku_ve_tazelik(tmp_path: Path):
    yol = tmp_path / "oranlar.csv"
    oranlar.kaydet(_hesap(), yol)
    assert oranlar.oku(yol, bugun=date(2026, 12, 11)) is not None
    assert oranlar.oku(yol, bugun=date(2026, 12, 20)) is None
    assert oranlar.oku(tmp_path / "yok.csv") is None


def test_tarama_hesaplanan_orani_kullanir():
    ev = oranlar.evrene_uygula(_evren(), _hesap())
    m = {"fk": 3.3, "fd_favok": 0.0, "net_borc_favok": 1.0}          # borsapy info'dan gelenler
    m = tarama._evrenle_birlestir(m, ev.loc["KTLEV"])
    assert m["fk"] == 2.96                                             # bizim hesap
    assert m["fd_favok"] is None and m["net_borc_favok"] is None       # finansta tanımsız, kaynaktan doldurulmaz
    m = tarama._evrenle_birlestir({"fk": 9.9}, ev.loc["BBB"])          # hesap yok: eski davranış (doluysa korunur)
    assert m["fk"] == 9.9


def test_akil_sagligi_oran_kontrolu():
    ev = oranlar.evrene_uygula(_evren(), _hesap())
    b = ak.oran_kaynak_kontrolu("KTLEV", ev.loc["KTLEV"].to_dict())
    kurallar = {x.kural for x in b}
    assert "oran_yahoo_farkli" in kurallar and "tek_seferlik_kar" in kurallar
    assert all(x.tur == "kaynak" for x in b)
    b = ak.oran_kaynak_kontrolu("BBB", ev.loc["BBB"].to_dict())
    assert [x.kural for x in b] == ["oran_hesaplanamadi"]
    assert ak.oran_kaynak_kontrolu("AAA", _evren().loc["AAA"].to_dict()) == []         # hesap hiç uygulanmamış
    assert "Uygulanmadı" in "\n".join(ak.oran_hesabi_bolumu(_evren(), ["AAA"]))
    assert "Taranan 2 hissenin 1'inde" in "\n".join(ak.oran_hesabi_bolumu(ev, ["AAA", "BBB"]))


def test_rapor_uretilir():
    df = _hesap().assign(fk_isy=[2.96, 5.0], fark_fk_isy=[0.0, 0.1], bist100=[False, True], sektor=[None, "Gıda, içecek"])
    metin = oranlar.markdown(df)
    assert "Kaynaklar arası oran farkları" in metin and "KTLEV" in metin and "TANIMLAR" in metin


def test_serbest_nakit_esas_faaliyet_ve_finansman_satirlari():
    """FCF = işletme nakit akışı − |yatırım harcaması| (son 12 ay); finansman + parasal etki işaretli toplanır."""
    df = _sanayi(**{
        "  Sabit Sermaye Yatırımları": [-90, -60, -30, -100, -75, -50, -25, -80, -60],
        "Serbest Nakit Akım": [999] * 9,   # kendi hesabımız varken kullanılmaz
        "(Esas Faaliyet Dışı) Finansal Gelirler": [30, 20, 10, 40, 30, 20, 10, 30, 20],
        "(Esas Faaliyet Dışı) Finansal Giderler (-)": [-60, -40, -20, -80, -60, -40, -20, -60, -40],
        "Vergi Öncesi Diğer Gelir ve Giderler": [5, 5, 5, 5, 5, 5, 5, 5, 5],
    })
    h = oranlar.hesapla(oranlar.kalemleri_ayikla(df, "sanayi"), "sanayi", 1000.0, "Gıda, içecek")
    cfo, capex = 150 + 160 - 120, 90 + 100 - 75
    assert h["fcf_soy"] == pytest.approx(cfo - capex)
    esas = (270 + 300 - 225) - (45 + 50 - 38) - (45 + 50 - 37)
    assert h["esas_soy"] == pytest.approx(esas)
    fin = (30 + 40 - 30) + (-60 - 80 + 60)
    assert h["fin_parasal_soy"] == pytest.approx(fin + 5)
    favok = esas + (60 + 80 - 60)
    assert h["favok_fin_karsilama"] == pytest.approx(favok / -fin, abs=0.01)
    # Yatırım harcaması satırı yoksa İş Yatırım'ın serbest nakit akımı kullanılır
    df2 = _sanayi(**{"Serbest Nakit Akım": [10, 5, 2, 20, 10, 5, 2, 10, 5]})
    h2 = oranlar.hesapla(oranlar.kalemleri_ayikla(df2, "sanayi"), "sanayi", 1000.0, "Gıda, içecek")
    assert h2["fcf_soy"] == pytest.approx(10 + 20 - 10)
    assert h2["favok_fin_karsilama"] is None
