import pandas as pd
import yaml

from src import bist_baglam as bb


def test_yabanci_payi_agirlikli_ve_aylik_degisim():
    ev = pd.DataFrame({"yabanci_payi": [0.5] * 60 + [0.2] * 40, "piyasa_degeri_mn_tl": [100.0] * 100,
                       "yabanci_degisim_1a_puan": [0.0] * 100, "bist100": [True] * 100})
    y = bb.yabanci_payi(ev)
    assert abs(y["simdi"] - 0.38) < 1e-9 and abs(y["degisim_puan"]) < 1e-9
    assert "%38,0" in bb.yabanci_payi_metni(y)
    assert bb.yabanci_payi(None) is None


def test_bist100_faktor_ayari():
    d = yaml.safe_load(open("config/faktorler.yaml", encoding="utf-8"))
    t = d["emtia"]["BIST 100"]
    assert t["hedef"] == "xu100" and all(f in d["seriler"] for f in t["faktorler"])
    assert "ertesi sabah" in t["not"]


def test_yatirimci_sayisi_ayristir_ve_satir():
    from src import bist_baglam as bb
    metin = ("2025 - DECEMBER 2026 - JANUARY 2026 - FEBRUARY\n3.1 - Number of Investors with\nBalance in Equities "
             "6.513.731 6.566.740 6.505.013 3.2 - Other 1.234.567")
    seri = bb.yatirimci_ayristir(metin)
    assert seri == [("2025-12", 6513731), ("2026-01", 6566740), ("2026-02", 6505013)]
    satir = bb.yatirimci_satiri(seri)
    assert "6,51 milyon (Şubat 2026)" in satir and "-62 bin" in satir
    assert bb.yatirimci_ayristir("ilgisiz metin") == [] and bb.yatirimci_satiri([]) is None


def test_tahvil_satiri():
    from src import bist_baglam as bb
    s = bb.tahvil_satiri([{"ad": "TR 2 yıllık tahvil", "deger": 41.81, "degisim_bp": -21.7}])
    assert "%41,81" in s and "-22 bp" in s
    assert bb.tahvil_satiri([]) is None


def test_yatirimci_sayisi_ayri_deger_satirlari():
    from src import bist_baglam as bb
    metin = ("MKK SYSTEM STATISTICS\n2026 - SEPTEMBER 2026 - OCTOBER 2026 - NOVEMBER\n1 - Number of Accounts Opened\n"
             "Monthly\n2 - Number of Investors\n3 - Number of Investors with Securities\nHoldings\n"
             "3.1 -  Number of Investors with\nBalance in Equities\n3.2 - Number of Investors with Balance\nin Funds\n"
             "649.523 552.992 377.362\n39.001.729 39.129.437 39.225.441\n11.016.033 10.924.993 10.795.069\n"
             "6.806.877 6.702.785 6.551.215\n32.162 34.270 31.354\n")
    assert bb.yatirimci_ayristir(metin) == [("2026-09", 6806877), ("2026-10", 6702785), ("2026-11", 6551215)]
