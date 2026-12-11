"""Özet kutuları ve arka plan taraması (11.12.2026: kutular 75 dk'ya kadar eski, tarama sayfadan çıkınca kesiliyordu)."""
from __future__ import annotations

import threading

import pandas as pd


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
