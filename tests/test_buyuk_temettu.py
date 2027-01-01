"""Büyük temettü düşüşü bölünme sanılıp TL geçmişini kaydırmasın (02.01.2027): ISMEN 28.03.2025, NUHCM 17.03.2026, BASCM 21.10.2026."""
from datetime import date

import pandas as pd
import pytest

from src import veri

GUN = "2026-01-08"


def _df(c, hacim=1000.0, bas="2026-01-01"):
    s = pd.Series([float(x) for x in c], pd.bdate_range(bas, periods=len(c)))
    return pd.DataFrame({"Open": s, "High": s, "Low": s, "Close": s, "Volume": hacim})


@pytest.fixture(autouse=True)
def temiz(monkeypatch):
    monkeypatch.setattr(veri, "_TEMETTU", {})
    monkeypatch.setattr(veri, "_temettu_kaydi", lambda kod, gun: False)


def _kaynak(monkeypatch, cevap):
    istek = []
    monkeypatch.setattr(veri, "_temettulu_degisim", lambda kod, gun: istek.append((kod, f"{gun:%Y-%m-%d}")) or cevap)
    return istek


def test_yalniz_temettu_kadari_duzeltilir_gercek_dusus_kalir(monkeypatch):
    istek = _kaynak(monkeypatch, -0.05)                    # temettü geri eklenince o gün %5 gerçek düşüş
    ham = _df([100, 102, 104, 103, 100, 82, 83, 84])       # 8 Ocak: %18 düşüş, temettü payı 1 - 0,82/0,95
    c = 0.82 / 0.95
    duz = veri.kurumsal_islem_duzelt(ham, "ISMEN")
    assert duz["Close"].iloc[0] == pytest.approx(100 * c) and duz["Volume"].iloc[0] == pytest.approx(1000 / c)
    assert duz["Close"].pct_change().iloc[5] == pytest.approx(-0.05)
    assert duz.attrs["temettu"] == [[GUN, pytest.approx(c)]]
    g = veri.gercek_fiyat(duz)
    pd.testing.assert_frame_equal(g, ham, check_flags=False)
    assert g.attrs == {"gercek_temettu": [[GUN, pytest.approx(c)]]}
    assert duz["Close"].iloc[0] == pytest.approx(100 * c)  # girdi bozulmaz
    assert veri.gercek_fiyat(g) is g                       # ikinci kez uygulanınca bir daha kaydırmaz
    veri.kurumsal_islem_duzelt(ham, "ISMEN")
    assert istek == [("ISMEN", GUN)]                       # aynı gün bir kez sorulur


def test_bolunme_ve_bedelli_duzeltmesi_kalir(monkeypatch):
    _kaynak(monkeypatch, -0.50)                            # temettülü seride de sıçrama var: bölünme
    duz = veri.kurumsal_islem_duzelt(_df([100, 102, 104, 103, 100, 50, 51, 52]), "VAKFN")
    assert veri.gercek_fiyat(duz) is duz and duz["Close"].iloc[0] == pytest.approx(50)


def test_sermaye_azaltimi_temettu_sayilmaz(monkeypatch):
    istek = _kaynak(monkeypatch, 0.0)
    duz = veri.kurumsal_islem_duzelt(_df([1, 1, 1, 1, 1, 2.16, 2.2, 2.2]), "TSPOR")
    assert duz["Close"].iloc[0] == pytest.approx(2.16) and veri.gercek_fiyat(duz) is duz and not istek


def test_bolunme_ve_temettu_ayni_hissede(monkeypatch):
    monkeypatch.setattr(veri, "_temettulu_degisim", lambda kod, gun: 0.0 if f"{gun:%Y-%m-%d}" == GUN else -0.5)
    duz = veri.kurumsal_islem_duzelt(_df([100, 100, 50, 50, 50, 40, 40]), "X")     # 3. gün bölünme, 6. gün %20 temettü
    assert duz["Close"].tolist() == pytest.approx([40] * 7)
    assert veri.gercek_fiyat(duz)["Close"].tolist() == pytest.approx([50, 50, 50, 50, 50, 40, 40])


def test_kaynak_yoksa_temettu_kaydina_bakilir(monkeypatch):
    _kaynak(monkeypatch, None)
    ham = _df([100, 102, 104, 103, 100, 82, 83])
    duz = veri.kurumsal_islem_duzelt(ham, "ISMEN")
    assert duz["Close"].iloc[0] == pytest.approx(82) and veri.gercek_fiyat(duz) is duz     # kayıt da bilmiyorsa bölünme sayılır
    monkeypatch.setattr(veri, "_temettu_kaydi", lambda kod, gun: True)
    duz = veri.kurumsal_islem_duzelt(ham, "ISMEN")
    assert duz["Close"].iloc[0] == pytest.approx(82) and veri.gercek_fiyat(duz)["Close"].iloc[0] == pytest.approx(100)
    assert veri._TEMETTU == {}                             # kaynak geri gelince yeniden sorulur


def test_toplam_getiri_temettuyu_bir_kez_sayar(monkeypatch):
    """Düzeltilmiş seri temettüyü içerir; temettü katkısı ikinci kez eklenmez, gerçek düşüş kaybolmaz."""
    from src import toplam_getiri as tg

    _kaynak(monkeypatch, -0.05)
    ham = _df([100] * 5 + [82] * 5)
    temettulu = ham["Close"].copy()
    temettulu.iloc[:5] = 82 / 0.95
    duz = veri.kurumsal_islem_duzelt(ham, "AAA")["Close"]
    assert tg.tv_katkisi(ham["Close"], temettulu, duz).sum() == 0
    assert duz.iloc[-1] / duz.iloc[0] == pytest.approx(0.95)


def test_temettu_kaydi_depodaki_ilk_kayittan(monkeypatch):
    monkeypatch.undo()
    from src import ortak_para

    monkeypatch.setattr(ortak_para, "DOSYA", ortak_para.KOK / "yok.json")
    for kod, gun in (("ISMEN", "2025-03-28"), ("NUHCM", "2026-03-17"), ("BASCM", "2026-10-21"), ("TTKOM", "2022-04-28")):
        assert veri._temettu_kaydi(kod, pd.Timestamp(gun))
    assert not veri._temettu_kaydi("VAKFN", pd.Timestamp("2021-07-07")) and not veri._temettu_kaydi("YOK", pd.Timestamp("2026-01-08"))


def test_onbellek_dosyasi_temettuyu_saklar(tmp_path, monkeypatch):
    _kaynak(monkeypatch, 0.0)
    pytest.importorskip("pyarrow")
    duz = veri.kurumsal_islem_duzelt(_df([100, 100, 100, 100, 100, 82]), "ISMEN")
    duz.to_parquet(tmp_path / "a.parquet")
    assert pd.read_parquet(tmp_path / "a.parquet").attrs["temettu"] == [[GUN, pytest.approx(0.82)]]


def test_kagit_yarisi_buyuk_temettuyu_bir_kez_sayar(monkeypatch):
    from src import fonlar, kagit_yarisi as ky, toplam_getiri as tg

    _kaynak(monkeypatch, 0.0)
    ham = _df([100] * 5 + [80] * 5)                        # 20 TL temettü: brüt getiri 0, net -%3
    monkeypatch.setattr(veri, "fiyat_gecmisi", lambda *a, **k: veri.kurumsal_islem_duzelt(ham, "AAA"))
    monkeypatch.setattr(tg, "isy_verisi", lambda kodlar: ({"AAA": pd.Series({pd.Timestamp(GUN): 20.0})}, {}))
    monkeypatch.setattr(fonlar, "endeks_serisi", lambda *a, **k: ham["Close"])
    monkeypatch.setattr(fonlar, "fon_gecmis", lambda kod: ham["Close"])
    hisse = ky.veri(["AAA"], date(2026, 1, 1))[0]
    assert hisse["AAA"].iloc[-1] / hisse["AAA"].iloc[0] == pytest.approx(0.8 + 0.2 * ky.tanim()["temettu_net"])


def test_grafik_gercek_fiyati_ve_notu_gosterir(monkeypatch):
    import streamlit_app as sa

    _kaynak(monkeypatch, 0.0)
    ham = _df([100] * 300 + [80] * 30, bas="2025-09-01")
    g = veri.gercek_fiyat(veri.kurumsal_islem_duzelt(ham, "BASCM"))
    s = sa.yillik_fiyat_serisi(g)
    assert s["fiyat"].iloc[0] == pytest.approx(100) and s["fiyat"].iloc[-1] == pytest.approx(80)
    assert s["ort200"].iloc[-1] == pytest.approx(80) and s["ort200"].iloc[200] == pytest.approx(100)   # ortalama temettüyü düşüş saymaz
    n = sa.buyuk_temettu_notu(g, s["tarih"].iloc[0])
    assert "%20 kadarı ödenen büyük temettüdür" in n and sa.buyuk_temettu_notu(ham, s["tarih"].iloc[0]) == ""


def test_temettulu_seri_gunu_kapsayacak_kadar_istenir(monkeypatch):
    """Kaynak en yeni mumdan geriye sayar: bitiş tarihi verilirse eski gün gelmiyordu (02.01.2027)."""
    import sys
    import types

    istek = {}

    class T:
        def __init__(self, kod):
            pass

        def history(self, **k):
            istek.update(k)
            return _df([82] * 5 + [83] * 3)

    monkeypatch.setitem(sys.modules, "borsapy", types.SimpleNamespace(Ticker=T))
    assert veri._temettulu_degisim("ISMEN", pd.Timestamp(GUN)) == pytest.approx(83 / 82 - 1)
    assert istek["adjustment"] == "dividends" and "end" not in istek and istek["start"] < GUN
    assert veri._temettulu_degisim("ISMEN", pd.Timestamp("2025-01-08")) is None      # gün gelmediyse "bilinmiyor"
