"""src/fonlar.py: aday süzme, takip farkı, reel net, puan (ağsız)."""
import numpy as np
import pandas as pd
import pytest

from src import fonlar as fn

AYAR = fn.ayar_oku()


def _seri(yillik, gun=800, bas="2023-01-02"):
    idx = pd.bdate_range(bas, periods=gun)
    g = (1 + yillik) ** (1 / 252) - 1
    return pd.Series(100 * (1 + g) ** np.arange(gun), index=idx)


def test_bist30_adaylari_dis_ve_serbest_haric():
    k = AYAR["kovalar"]["bist30"]
    ucret = [{"name": "İş Portföy BIST 30 Endeksi Hisse Senedi Fonu (Hisse Senedi Yoğun Fon)"},
             {"name": "X PORTFÖY BIST 30 DIŞI ŞİRKETLER ENDEKSİ HİSSE SENEDİ FONU"},
             {"name": "Y PORTFÖY BIST 30 ENDEKSİ HİSSE SENEDİ SERBEST FON"},
             {"name": "Z PORTFÖY BIST 100 ENDEKSİ HİSSE SENEDİ FONU"}]
    assert [u["name"][:2] for u in fn.adaylar(ucret, k)] == ["İş"]


def test_katilim_ve_altin_adaylari():
    ucret = [{"name": "KUVEYT TÜRK PORTFÖY KATILIM PARA PİYASASI FONU"},
             {"name": "A PORTFÖY KATILIM HİSSE SENEDİ FONU"},
             {"name": "B PORTFÖY PARA PİYASASI FONU"},
             {"name": "C PORTFÖY ALTIN KATILIM FONU"},
             {"name": "D PORTFÖY GÜMÜŞ FONU"}]
    assert [u["name"][0] for u in fn.adaylar(ucret, AYAR["kovalar"]["katilim"])] == ["K"]
    assert [u["name"][0] for u in fn.adaylar(ucret, AYAR["kovalar"]["altin"])] == ["C"]


def test_takip_farki_ve_hatasi():
    k = _seri(0.30)
    f = _seri(0.28)
    t = fn.takip(f, k, yil=3)
    assert t["fark"] == pytest.approx(-0.02, abs=0.002)
    assert t["takip_hatasi"] == pytest.approx(0, abs=1e-6)
    assert t["yil"] > 2.9


def test_takip_hafta_sonu_kiyasini_hizalar():
    # gram altın hafta sonu da fiyatlanır; fonun günlerine hizalanır
    idx = pd.date_range("2024-01-01", periods=730)
    k = pd.Series(np.linspace(100, 200, 730), index=idx)
    f = k[k.index.dayofweek < 5] * 0.99
    t = fn.takip(f, k, yil=3)
    assert abs(t["fark"]) < 0.01


def test_reel_net_stopaj_ve_tufe():
    f = _seri(0.40, gun=760)
    tufe = pd.Series((1.02) ** np.arange(40), index=pd.date_range("2022-12-31", periods=40, freq="ME"))
    r0 = fn.reel_net(f, tufe, 0.0)
    r1 = fn.reel_net(f, tufe, 0.175)
    assert r1 < r0
    # stopajsız: 1,40 / 1,02^12 - 1
    assert r0 == pytest.approx(1.40 / 1.02 ** 12 - 1, abs=0.03)


def test_puan_ucret_dusuk_buyukluk_yuksek_iyi():
    s = [{"kod": "A", "ucret": 1.0, "buyukluk": 5e9, "takip_fark": 0.01},
         {"kod": "B", "ucret": 2.0, "buyukluk": 1e9, "takip_fark": -0.01},
         {"kod": "C", "ucret": None, "buyukluk": 2e9, "takip_fark": 0.0}]
    fn.puanla(s, {"takip": 0.5, "ucret": 0.25, "buyukluk": 0.25})
    assert s[0]["puan"] == 100.0 and s[1]["puan"] == 0.0 and 0 < s[2]["puan"] < 100


def test_kova_sirala_farkli_endeks_ve_kucuk_fon_onerilmez():
    kova = AYAR["kovalar"]["bist30"]
    s = [{"kod": "A", "ucret": 1.5, "buyukluk": 3e9, "takip_fark": 0.02, "gun": 700, "ana_pay": 0.95},
         {"kod": "B", "ucret": 1.0, "buyukluk": 5e7, "takip_fark": 0.03, "gun": 700, "ana_pay": 0.95},
         {"kod": "Z30EA", "byf": True, "islem_tl": 5e6, "gun": 700, "farkli_endeks": True, "takip_fark": 0.1},
         {"kod": "D", "ucret": 1.2, "buyukluk": 2e9, "takip_fark": 0.01, "gun": 100, "ana_pay": 0.95},
         {"kod": "E", "ucret": 1.2, "buyukluk": 2e9, "takip_fark": 0.01, "gun": 700}]
    out = fn.kova_sirala(s, kova, AYAR)
    assert out[0]["kod"] == "A" and out[0]["oneri"]
    neden = {x["kod"]: x["neden"] for x in out}
    assert neden["B"] == "fon küçük" and "farklı" in neden["Z30EA"] and "kısa" in neden["D"]
    assert neden["E"] == "varlık dağılımı alınamadı"


def test_ozet_satirlari_kisa():
    v = {"tarih": "2026-12-21", "yil": 3, "eksik": ["X"], "kovalar": {"bist30": {
        "ad": "BIST 30 endeks fonu", "kiyas": "XU030", "kiyas_yillik": 0.3, "stopaj": 0.0,
        "fonlar": [{"kod": "A", "uygun": True, "puan": 80, "ucret": 1.5, "buyukluk": 3e9, "takip_fark": 0.02,
                    "reel_net": 0.01}]}}}
    sat = fn.ozet_satirlari(v)
    assert len(sat) <= 12 and "A puan 80" in sat[2]


def test_guvenlik_elemeleri():
    kova = AYAR["kovalar"]["katilim"]
    s = [{"kod": "A", "ucret": 1.0, "buyukluk": 5e9, "gun": 700, "faizli_pay": 0.02, "sicrama": 0.002},
         {"kod": "B", "ucret": 1.1, "buyukluk": 5e9, "gun": 700, "faizli_pay": 0.30, "sicrama": 0.002},
         {"kod": "C", "ucret": 1.0, "buyukluk": 5e9, "gun": 700, "faizli_pay": 0.0, "sicrama": 0.04},
         {"kod": "D", "ucret": 3.5, "buyukluk": 5e9, "gun": 700, "faizli_pay": 0.0, "sicrama": 0.001},
         {"kod": "E", "ucret": 1.2, "buyukluk": 5e9, "gun": 700, "faizli_pay": 0.0, "sicrama": 0.001}]
    out = {x["kod"]: x for x in fn.kova_sirala(s, kova, AYAR)}
    assert out["A"]["uygun"] and out["E"]["uygun"]
    assert "faizli" in out["B"]["neden"] and "sıçrama" in out["C"]["neden"] and "ücret" in out["D"]["neden"]
    assert out["A"]["gerekce"].startswith("Öne çıkan") and out["B"]["gerekce"].startswith("Önerilmez")


def test_ana_varlik_payi_ve_sicrama():
    kova = AYAR["kovalar"]["altin"]
    assert fn.onerilebilir({"ana_pay": 0.5, "gun": 700, "buyukluk": 1e9}, AYAR, kova)[0] is False
    k = _seri(0.3)
    f = k.copy()
    f.iloc[400:] *= 1.10          # tek günde %10 sıçrama
    assert fn.sicrama(f, k) > 0.09
    assert fn.sicrama(k * 0.99, k) < 1e-9


def test_varlik_paylari_son_tarih():
    d = pd.DataFrame({"Date": ["2026-12-18", "2026-12-19", "2026-12-19"],
                      "asset_type": ["Hisse Senedi", "Hisse Senedi", "Ters-Repo"], "weight": [50, 95, 5]})
    p = fn.varlik_paylari(d)
    assert p == {"hs": 0.95, "tr": 0.05}


def test_kiyastan_sapan_fon_elenir():
    kova = AYAR["kovalar"]["altin"]
    s = [{"kod": k, "ucret": 1.0, "buyukluk": 5e9, "gun": 700, "ana_pay": 0.95, "sicrama": 0.01, "takip_fark": f}
         for k, f in [("A", -0.01), ("B", -0.015), ("C", -0.02), ("H", 0.084)]]
    out = {x["kod"]: x for x in fn.kova_sirala(s, kova, AYAR)}
    assert not out["H"]["uygun"] and "sapıyor" in out["H"]["neden"]
    assert out["A"]["uygun"]
    k2 = AYAR["kovalar"]["katilim"]
    n = fn.onerilebilir({"akran_fark": 0.05, "gun": 700, "buyukluk": 5e9, "faizli_pay": 0.0}, AYAR, k2)
    assert n == (False, "benzer fonlardan çok farklı gidiyor")


def test_dene_dataframe_ve_bos(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    df = pd.DataFrame({"Price": [1.0, 2.0]})
    assert fn._dene(lambda: df, "x") is df
    say = []
    assert fn._dene(lambda: say.append(1) or {}, "y") is None and len(say) == 3
