import numpy as np
import pandas as pd

from src import teknik_gorunum as tg


def _df(kapanis):
    k = pd.Series(kapanis, index=pd.bdate_range("2025-01-01", periods=len(kapanis)), dtype=float)
    return pd.DataFrame({"Open": k, "High": k * 1.01, "Low": k * 0.99, "Close": k})


def test_yukselen_trend_al_agirlikli():
    t = tg.hesapla(_df(np.linspace(100, 200, 250) + np.sin(np.arange(250)) * 0.5))
    assert t["sayim"]["AL"] > t["sayim"]["SAT"]
    assert t["genel"] in ("Al", "Güçlü al")
    assert all(o["aksiyon"] == "AL" for o in t["ortalamalar"])
    assert len(t["ortalamalar"]) == 10 and len(t["osilatorler"]) == 5


def test_dusen_trend_sat_agirlikli():
    t = tg.hesapla(_df(np.linspace(200, 100, 250) + np.sin(np.arange(250)) * 0.5))
    assert t["genel"] in ("Sat", "Güçlü sat")
    rsi = next(o for o in t["osilatorler"] if o["ad"].startswith("RSI"))
    assert rsi["deger"] < 50


def test_kisa_seride_uzun_ortalama_yok():
    t = tg.hesapla(_df(np.linspace(100, 110, 60)))
    ort100 = [o for o in t["ortalamalar"] if "(100)" in o["ad"]]
    assert all(o["deger"] is None and o["aksiyon"] is None for o in ort100)


def test_rsi_esikleri():
    # Sürekli yükselişte RSI 70 üstü -> SAT (aşırı alım)
    t = tg.hesapla(_df(np.linspace(100, 300, 120)))
    rsi = next(o for o in t["osilatorler"] if o["ad"].startswith("RSI"))
    assert rsi["deger"] > 70 and rsi["aksiyon"] == "SAT"


def test_genel_etiket():
    assert [tg.genel_etiket(p) for p in (-0.8, -0.3, 0, 0.3, 0.8)] == ["Güçlü sat", "Sat", "Nötr", "Al", "Güçlü al"]
