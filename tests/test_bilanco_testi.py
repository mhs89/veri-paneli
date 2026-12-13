from src import bilanco_testi as bt
from src import temel_skor as ts


def test_bilanco_b_agirlikli():
    # net borç/FAVÖK 1,0 -> 4; karşılama 6 -> 4; cari 2,0 -> 5  => 0,4*4 + 0,4*4 + 0,2*5 = 4,2
    assert abs(bt.bilanco_b({"net_borc_favok": 1.0, "favok_fin_karsilama": 6.0, "cari_oran": 2.0}) - 4.2) < 1e-9
    # net nakit 5 puan; karşılama yok -> ağırlık diğerlerine
    assert abs(bt.bilanco_b({"net_borc_favok": -0.5, "cari_oran": 0.7}) - (0.4 * 5 + 0.2 * 1) / 0.6) < 1e-9
    assert bt.bilanco_b({}) is None


def test_finans_sirketinde_bilanco_degismez():
    m = {"banka": True, "sermaye_yeterlilik": 0.17, "takipteki_kredi_orani": 0.025, "net_borc_favok": 9.0}
    assert bt.grup_puanlari_b(m)["bilanco"] == ts.grup_puanlari(m)["bilanco"]
    s = {"net_borc_favok": 5.0, "favok_fin_karsilama": 1.0, "cari_oran": 0.5, "sektor": "Otomotiv"}
    assert bt.grup_puanlari_b(s)["bilanco"] == 1.0


def test_on_kayit_var():
    from src import dogruluk as dg
    assert dg.kayitli_mi("bilanco_testi")
