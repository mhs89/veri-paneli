"""Ortak test ayarı: TMS 29 enflasyon endeksi testler arasında taşınmaz ve ağdan indirilmez.

15.12.2026 (PR #72): CI'da yavaş koşan arayüz duman testi zaman aşımına uğrayınca uygulama TCMB'den endeksi yükleyip
modül değişkeninde bıraktı; sonraki mali tablo testleri rakamları enflasyona göre çevirdi ve kırıldı. Endeks gereken
test onu kendisi verir (tms29.ayarla) ya da monkeypatch ile kurar.
"""
import pytest


@pytest.fixture(autouse=True)
def _tms29_yalitim(monkeypatch):
    from src import tms29
    monkeypatch.setattr(tms29, "_ENDEKS", None)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: False)
    yield
