import pandas as pd

from src import sirket_kutusu as sk
from src import temel_ozet as to
from src import tms29

# LINK'in İş Yatırım'daki yıl başından birikimli rakamları (TL), en yeni ilk sütun (15.12.2026, borsapy)
DONEM = ["2026Q3", "2026Q2", "2026Q1", "2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4"]
SATIS = [899109034, 690978307, 426919512, 1771735146, 1506489707, 762115217, 385776680, 773268647]
BRUT = [657332091, 474487387, 290926051, 480017595, 443858690, 337429943, 156894378, 354873537]
NET = [130949112, 246081605, 179708663, 398054107, 194831643, 213104462, 48301416, 333310095]


def _link_gelir():
    return pd.DataFrame({d: {"Satış Gelirleri": s, "Ticari Faaliyetlerden Brüt Kar (Zarar)": b,
                             "Ana Ortaklık Payları": n} for d, s, b, n in zip(DONEM, SATIS, BRUT, NET)})


def test_link_tek_ceyrek_ayristirma_dogru():
    g = to.gelir_serileri(_link_gelir())
    assert round(g.at["2026Q1", "satis"] / 1e6) == 427
    assert round(g.at["2026Q2", "satis"] / 1e6) == 264
    assert round(g.at["2026Q3", "satis"] / 1e6) == 208
    assert round(g.at["2026Q3", "net_kar"] / 1e6) == -115      # 3. çeyrek tek başına zarar
    assert round(g.at["2025Q3", "satis"] / 1e6) == 744         # 2025'in düşük marjlı büyük çeyreği
    # son 12 ay net kâr: 2025 yıllık - 2025 9 ay + 2026 9 ay = +334 mn (zarar değil)
    assert round(g.at["2026Q3", "net_kar_yillik"] / 1e6) == 334


def test_link_kutu_satis_duser_brut_kar_artar():
    o = sk.gelir_ozeti(to.gelir_serileri(_link_gelir()), endeks={})
    assert o["donem"] == "2026Q3" and not o["reel"]           # TÜFE yok: nominal
    assert round(o["satis_yoy"], 2) == round(208.1 / 743.7 - 1, 2)
    assert o["brut_yoy"] > 0.5                                 # brüt kâr 106 -> 183 mn
    assert 0.85 < o["marj_ceyrek"] < 0.9
    assert o["marj_12a"] > 0.5 and o["marj_12a_0"] is None   # 2024Q3 tabloda yok: bir yıl önceki 12 ay bilinmez


def test_reel_degisim_tufe_ile():
    endeks = {tms29.anahtar(2025, 3): 100.0, tms29.anahtar(2026, 3): 130.0}
    d, reel = sk._reel_degisim(130.0, 100.0, "2026Q3", endeks)
    assert reel and abs(d) < 1e-9
    assert sk._reel_degisim(10.0, -5.0, "2026Q3", endeks) == (None, False)


def test_satirlar_ve_baslik():
    k = sk.satirlar("LINK", "  Muhasebe   ve ERP yazılımı geliştirir. " * 3, to.gelir_serileri(_link_gelir()),
                    {"kurum_dagilim": None}, endeks={}, sirket_notlari={})
    ad = [a for a, _ in k["satirlar"]]
    assert ad[:2] == ["Ne yapıyor", "Satışlar"] and "Brüt marj" in ad and "Aracı kurum" in ad
    assert "küçülüyor" in dict(k["satirlar"])["Satışlar"]
    assert "büyüyor" in dict(k["satirlar"])["Brüt kâr"]
    assert "bulunamadı" in dict(k["satirlar"])["Aracı kurum"]
    assert k["baslik_eki"].startswith("satış −%")


def test_banka_ve_notlar():
    k = sk.satirlar("XBANK", None, None, {"kurum_dagilim": "5/2/1", "hedef_ort": 12.5, "hedef_potansiyel": 0.2},
                    sirket_notlari={"XBANK": {"yatirim": "Yeni şube ağı", "kaynak": "KAP, 01.01.2026"}})
    d = dict(k["satirlar"])
    assert "alınamadı" in d["Ne yapıyor"] and "Banka" in d["Satışlar"]
    assert d["Aracı kurum"].startswith("8 kurum") and "12,50 TL" in d["Aracı kurum"]
    assert "KAP, 01.01.2026" in d["Şirketin açıklaması"]


def test_faaliyet_kisa():
    assert sk.faaliyet_kisa(None) is None and sk.faaliyet_kisa("  ") is None
    uzun = "Kelime " * 80
    t = sk.faaliyet_kisa(uzun)
    assert len(t) <= sk.AZAMI_FAALIYET + 1 and t.endswith("…")


def test_not_dosyasi_okunur_ve_kaynakli():
    n = sk.notlar()
    for kod, v in n.items():
        assert v.get("yatirim") and v.get("kaynak"), kod
    assert "açıklama yapmadı" in n["LINK"]["yatirim"]
