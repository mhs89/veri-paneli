"""Küresel piyasa kartı: ağsız hesap testleri (yalnız bilgi kartı; skora girmez)."""
from __future__ import annotations

import pandas as pd
import pytest

from src import kuresel


def _s(degerler, bas="2026-12-07"):
    return pd.Series(degerler, index=pd.date_range(bas, periods=len(degerler), freq="D"), dtype=float)


def test_fiyat_gunluk_yuzde():
    r = kuresel.satir("DAX", _s([100.0, 102.0]))
    assert r["deger"] == 102.0 and r["degisim"] == pytest.approx(0.02) and r["degisim_bp"] is None
    assert r["grup"] == "Küresel"


def test_faiz_baz_puan():
    r = kuresel.satir("ABD 10 yıllık faiz", _s([4.10, 4.15]))
    assert r["degisim_bp"] == pytest.approx(5.0) and r["degisim"] is None


def test_tek_gun_ve_bos_seri():
    assert kuresel.satir("DAX", _s([100.0]))["degisim"] is None
    assert kuresel.satir("DAX", _s([])) is None
    assert kuresel.satir("DAX", None) is None


def test_ons_turetilir_ve_oran():
    seriler = {"Gram altın": _s([6000.0, 6200.0]), "Gram gümüş": _s([75.0, 77.5]), "Dolar/TL": _s([42.0, 42.0])}
    veri = {r["ad"]: r for r in kuresel.kart_verisi(seriler)}
    assert veri["Ons altın ($)"]["deger"] == pytest.approx(6200 / 42 * 31.1035)
    assert veri["Ons gümüş ($)"]["deger"] == pytest.approx(77.5 / 42 * 31.1035)
    assert veri["Altın/gümüş oranı"]["deger"] == pytest.approx(80.0)
    assert veri["Altın/gümüş oranı"]["degisim"] == pytest.approx(0.0)


def test_sira_ve_eksik_kalem_atlanir():
    seriler = {"BIST 100": _s([10000.0, 10100.0]), "S&P 500 vadeli": _s([6000.0, 5940.0])}
    veri = kuresel.kart_verisi(seriler, tahvil={"TR 10 yıllık tahvil": (28.03, 0.42)}, politika=38.0)
    adlar = [r["ad"] for r in veri]
    assert adlar == ["S&P 500 vadeli", "BIST 100", "TR 10 yıllık tahvil", "TCMB politika faizi"]
    tahvil = veri[2]
    assert tahvil["degisim_bp"] == pytest.approx(42.0) and tahvil["tur"] == "faiz"
    assert veri[3]["degisim_bp"] is None


def test_yahoo_ayikla_cok_ve_tek_sembol():
    idx = pd.date_range("2026-12-08", periods=2, freq="D", tz="UTC")
    cok = pd.DataFrame({("Close", "ES=F"): [1.0, 2.0], ("Close", "^N225"): [float("nan"), 3.0],
                        ("Open", "ES=F"): [0.0, 0.0]}, index=idx)
    cok.columns = pd.MultiIndex.from_tuples(cok.columns)
    s = kuresel.yahoo_ayikla(cok, ["ES=F", "^N225", "YOK"])
    assert list(s["ES=F"]) == [1.0, 2.0] and list(s["^N225"]) == [3.0] and "YOK" not in s
    assert s["ES=F"].index.tz is None
    tek = pd.DataFrame({"Close": [5.0, 6.0]}, index=idx)
    assert list(kuresel.yahoo_ayikla(tek, ["BZ=F"])["BZ=F"]) == [5.0, 6.0]
    assert kuresel.yahoo_ayikla(pd.DataFrame(), ["ES=F"]) == {}


def test_topla_kaynaklar_dusse_de_calisir(monkeypatch):
    def hata(*a, **k):
        raise RuntimeError("ağ yok")

    monkeypatch.setattr(kuresel, "_yahoo", hata)
    monkeypatch.setattr(kuresel, "_tahvil", hata)
    monkeypatch.setattr(kuresel, "_politika", hata)
    monkeypatch.setattr(kuresel, "_fred_dgs2", hata)
    monkeypatch.setattr(kuresel, "_borsapy", lambda kaynak, kod: _s([1.0, 1.1]) if kod == "XU100" else hata())
    import borsapy as bp
    monkeypatch.setattr(bp, "Crypto", hata)
    veri = kuresel.topla()
    assert [r["ad"] for r in veri] == ["BIST 100"]


def test_skora_girmez():
    """Kart yalnız bilgi: hiçbir puan/kural modülü küresel modülü kullanmaz."""
    from pathlib import Path
    kok = Path(__file__).resolve().parents[1] / "src"
    kullanan = [p.name for p in kok.glob("*.py") if p.name not in ("kuresel.py", "hazir_veri.py")
                and "kuresel" in p.read_text(encoding="utf-8")]
    assert kullanan == []
