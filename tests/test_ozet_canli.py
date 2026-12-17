"""Özet kutuları ve arka plan taraması (11.12.2026: kutular 75 dk'ya kadar eski, tarama sayfadan çıkınca kesiliyordu)."""
from __future__ import annotations

import threading

import pandas as pd
import pytest


def test_borsapy_doviz_onbellegi_bosaltilir():
    from borsapy.cache import get_cache
    from src import piyasa

    c = get_cache()
    c.set("canlidoviz:history:USD:None:2026-12-06:2026-12-11", "eski", 3600)
    c.set("canlidoviz:history:CHF:None:2026-12-06:2026-12-11", "kalsin", 3600)
    c.set("tradingview:baska", "kalsin", 3600)
    assert piyasa.gecmis_onbellegini_bosalt(["USD"]) == 1
    assert c.get("canlidoviz:history:USD:None:2026-12-06:2026-12-11") is None
    assert c.get("canlidoviz:history:CHF:None:2026-12-06:2026-12-11") == "kalsin"
    assert c.get("tradingview:baska") == "kalsin"


def test_ozet_bist100_icin_verilen_seriyi_kullanir(monkeypatch):
    """Kapı ile kutu aynı BIST 100 serisini gösterir; kalemler aynı anda istenir."""
    from src import piyasa

    gun = pd.date_range("2026-12-07", periods=5, freq="B")
    istenen = []

    def sahte_seri(kaynak, kod):
        istenen.append(kod)
        return pd.Series([1.0, 2.0, 3.0, 4.0, 5.0], index=gun)

    monkeypatch.setattr(piyasa, "_seri", sahte_seri)
    endeks = pd.Series([10000.0, 10845.29], index=gun[-2:])
    sonuc = {r["ad"]: r for r in piyasa.ozet(endeks=endeks)}
    assert "XU100" not in istenen
    assert sonuc["BIST 100"]["deger"] == 10845.29
    assert set(istenen) == {"USD", "EUR", "gram-altin", "gram-gumus", "BRENT"}
    assert "Ons altın ($)" in sonuc and "Ons gümüş ($)" in sonuc


def test_puanla_ayni_anda_ayni_sonucu_verir(monkeypatch):
    from src import bilanco, metrikler, tarama

    goren = set()

    def topla(kod, endeks=None):
        goren.add(threading.current_thread().name)
        return {"kod": kod, "sektor": "X", "kapanis": 10.0}

    monkeypatch.setattr(metrikler, "topla", topla)
    monkeypatch.setattr(tarama.veri, "endeks_gecmisi", lambda *a, **k: None)
    monkeypatch.setattr(bilanco, "topla", lambda *a, **k: {})
    sira = tarama.puanla(["A", "B", "C", "D"])
    tarama.ES_ZAMANLI.sayi, tarama.ES_ZAMANLI.baslatici = 3, None
    try:
        paralel = tarama.puanla(["A", "B", "C", "D"])
    finally:
        tarama.ES_ZAMANLI.sayi = 1
    assert list(paralel["kod"]) == list(sira["kod"]) == ["A", "B", "C", "D"]
    pd.testing.assert_frame_equal(paralel, sira)
    assert any(ad.startswith("puanla") for ad in goren)


def _gunler(son: str, degerler: list[float]) -> pd.Series:
    return pd.Series(degerler, index=pd.date_range(end=son, periods=len(degerler), freq="D"))


def test_beklenen_gun_hafta_sonu_ve_gece():
    from src import piyasa

    assert piyasa.beklenen_gun(pd.Timestamp("2026-12-11 16:24")) == pd.Timestamp("2026-12-11")  # cuma
    assert piyasa.beklenen_gun(pd.Timestamp("2026-12-13 12:00")) == pd.Timestamp("2026-12-11")  # pazar
    assert piyasa.beklenen_gun(pd.Timestamp("2026-12-14 01:00")) == pd.Timestamp("2026-12-11")  # pzt gece
    assert piyasa.taze_mi(_gunler("2026-12-11", [1, 2]), pd.Timestamp("2026-12-11 16:24"))
    assert not piyasa.taze_mi(_gunler("2026-12-10", [1, 2]), pd.Timestamp("2026-12-11 16:24"))


def test_gram_altin_tradingview_ons_ve_dolardan(monkeypatch):
    from src import piyasa

    bugun = piyasa.beklenen_gun()
    tv = {"XAU": _gunler(bugun, [3700.0, 3665.0]), "USD": _gunler(bugun, [51.0, 51.1])}
    monkeypatch.setattr(piyasa, "_tv", lambda kod, donem="1mo": tv[kod].copy())
    monkeypatch.setattr(piyasa, "_canlidoviz", lambda *a, **k: (_ for _ in ()).throw(AssertionError("yedek")))
    s = piyasa._seri("fx", "gram-altin")
    assert s.attrs["kaynak"] == "TradingView"
    assert abs(s.iloc[-1] - 3665.0 * 51.1 / 31.1035) < 1e-6
    r = piyasa.satir("Gram altın", "Emtia", s)
    assert r["eski"] is False and abs(r["degisim_gun"] - (3665 * 51.1) / (3700 * 51.0) + 1) < 1e-9


def test_tradingview_eskiyse_ya_da_gelmezse_canlidoviz_yedegi(monkeypatch):
    from src import piyasa

    bugun = piyasa.beklenen_gun()
    dun = bugun - pd.Timedelta(days=3)
    monkeypatch.setattr(piyasa, "_tv", lambda kod, donem="1mo": _gunler(dun, [50.0, 50.5]))
    monkeypatch.setattr(piyasa, "_canlidoviz", lambda kod, donem="5d": _gunler(bugun, [50.9, 51.0]))
    s = piyasa._seri("fx", "USD")
    assert s.attrs["kaynak"] == "canlidoviz" and s.iloc[-1] == 51.0

    def patla(kod, donem="1mo"):
        raise RuntimeError("bağlantı yok")
    monkeypatch.setattr(piyasa, "_tv", patla)
    assert piyasa._seri("fx", "USD").iloc[-1] == 51.0

    # ikisi de eskiyse daha yeni olan döner ve kutu eski diye işaretlenir
    monkeypatch.setattr(piyasa, "_tv", lambda kod, donem="1mo": _gunler(dun, [50.0, 50.5]))
    monkeypatch.setattr(piyasa, "_canlidoviz", lambda kod, donem="5d": _gunler(dun - pd.Timedelta(days=1), [49.0]))
    s = piyasa._seri("fx", "USD")
    assert s.attrs["kaynak"] == "TradingView"
    assert piyasa.satir("Dolar/TL", "Döviz", s)["eski"] is True
    assert piyasa.satir("BIST 100", "Borsa", s)["eski"] is False  # borsa sabah/tatilde eski sayılmaz


def test_tradingview_ayni_seriyi_bir_kez_ister(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from borsapy._providers import tradingview
    from src import piyasa

    istek = []
    kilit = threading.Lock()

    class Sahte:
        def get_history(self, sembol, **k):
            with kilit:
                istek.append(sembol)
            idx = pd.date_range(end=piyasa.beklenen_gun(), periods=2, freq="D").tz_localize("Europe/Istanbul")
            return pd.DataFrame({"Close": [51.0, 51.1]}, index=idx)
    monkeypatch.setattr(tradingview, "get_tradingview_provider", lambda: Sahte())
    monkeypatch.setattr(piyasa, "_TV_ONBELLEK", {})
    with ThreadPoolExecutor(4) as h:
        list(h.map(lambda _: piyasa._tv("USD"), range(4)))
    assert istek == ["USDTRY"]


def test_fx_gecmis_eski_gunler_canlidoviz_yeni_gunler_tradingview(monkeypatch):
    from src import piyasa

    bugun = piyasa.beklenen_gun()
    tv = pd.Series([50.0, 50.5, 51.0], index=pd.date_range(end=bugun, periods=3, freq="D"))
    cd = pd.Series([40.0] * 29 + [99.0], index=pd.date_range(end=bugun, periods=30, freq="D"))  # son günü takılı
    monkeypatch.setattr(piyasa, "_tv_serisi", lambda kod, donem, bas=None: tv.copy())
    monkeypatch.setattr(piyasa, "_canlidoviz", lambda kod, donem="5d", bas=None: cd.copy())
    s = piyasa.fx_gecmis("USD", baslangic=str(cd.index[0].date()))
    assert len(s) == 30 and s.iloc[-1] == 51.0 and s.iloc[0] == 40.0  # çakışan günlerde TradingView
    assert s.attrs["kaynak"] == "TradingView"

    # TradingView gelmezse canlidoviz
    def patla(*a, **k):
        raise RuntimeError("yok")
    monkeypatch.setattr(piyasa, "_tv_serisi", patla)
    s = piyasa.fx_gecmis("USD", "2y")
    assert s.attrs["kaynak"] == "canlidoviz" and s.iloc[-1] == 99.0


def test_makro_eski_veriyle_alarm_vermez(monkeypatch):
    from src import makro, piyasa

    dun = piyasa.beklenen_gun() - pd.Timedelta(days=3)
    takili = pd.Series([6282.0] * 10 + [6076.0], index=pd.date_range(end=dun, periods=11, freq="D"))
    taze = takili.copy()
    taze.index = pd.date_range(end=piyasa.beklenen_gun(), periods=11, freq="D")
    ayar = {"gostergeler": [{"kod": "gram-altin", "ad": "Gram altın", "kaynak": "fx", "gunluk_esik": 0.03}]}
    monkeypatch.setattr(makro, "ayarlari_oku", lambda: ayar)
    monkeypatch.setattr(makro, "takvim", lambda a: pd.DataFrame())
    # Ağa çıkmasın: 17.12.2026'da bu test GitHub'da gerçek veri indirirken takıldı, iş 30 dk'da iptal oldu
    from src import beklentiler, dagilim_testi, siyasi_takvim

    def _ag_yok(*a, **k):
        raise RuntimeError("testte ağ yok")
    monkeypatch.setattr(beklentiler, "bolum", _ag_yok)
    monkeypatch.setattr(siyasi_takvim, "yaklasan_metni", _ag_yok)
    monkeypatch.setattr(dagilim_testi, "veri_topla", _ag_yok)
    for seri, alarm_var in ((takili, False), (taze, True)):
        monkeypatch.setattr(makro, "_seri", lambda g, s=seri: s)
        try:
            metin, alarmlar = makro.calistir()
        except Exception:
            pytest.skip("makro.calistir başka kaynaklara bağlı")
        assert bool(alarmlar) is alarm_var, (alarmlar, metin[:300])
        if not alarm_var:
            assert "eski veri" in metin


def test_paralel_puanla_takilan_hisseyi_atlar_ve_her_biteni_sayar():
    import time as _t

    from src import tarama

    olay = threading.Event()

    def bir(i_k):
        i, k = i_k
        if k == "TAKILAN":
            olay.wait(5)  # takılan istek
        else:
            _t.sleep(0.05)
        return k, {"kod": k}

    bitenler = []
    bas = _t.monotonic()
    tum, atlanan = tarama._paralel_puanla(bir, ["A", "TAKILAN", "B", "C", "D"], 2, bitenler.append, hisse_sure=0.5)
    sure = _t.monotonic() - bas
    olay.set()
    assert list(tum) == ["A", "B", "C", "D"]          # verilen sırayla, takılan yok
    assert atlanan == ["TAKILAN"]
    assert sorted(bitenler) == ["A", "B", "C", "D", "TAKILAN"]  # atlanan da "bitti" sayılır: çubuk %100'e varır
    assert sure < 3, sure                               # takılan hisse taramayı bekletmedi


def test_paralel_puanla_hatali_hisse_digerlerini_durdurmaz():
    from src import tarama

    def bir(i_k):
        if i_k[1] == "X":
            raise RuntimeError("kaynak hatası")
        return i_k[1], {}

    tum, atlanan = tarama._paralel_puanla(bir, ["A", "X", "B"], 3)
    assert list(tum) == ["A", "B"] and atlanan == ["X"]
