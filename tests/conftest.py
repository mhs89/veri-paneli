"""Ortak test ayarı: TMS 29 enflasyon endeksi testler arasında taşınmaz ve ağdan indirilmez.

15.12.2026 (PR #72): CI'da yavaş koşan arayüz duman testi zaman aşımına uğrayınca uygulama TCMB'den endeksi yükleyip
modül değişkeninde bıraktı; sonraki mali tablo testleri rakamları enflasyona göre çevirdi ve kırıldı. Endeks gereken
test onu kendisi verir (tms29.ayarla) ya da monkeypatch ile kurar.

22.12.2026: bütün testler ağsız koşar. Sahte veriyle değiştirilmemiş tek bir çağrı, kaynak yavaşken duman testini 60 sn
zaman aşımına düşürdü; aylık ileri kayıt önce testleri koştuğu için o gün kayıt da yazılmazdı. Ad çözümü kapalı:
unutulan çağrı hemen hata verir, kod kaynağa ulaşılamamış gibi davranır.
"""
import socket

import pytest

_COZ = socket.getaddrinfo
_YEREL = {"localhost", "127.0.0.1", "::1", None, ""}


def _agsiz(host, *a, **k):
    if host in _YEREL:
        return _COZ(host, *a, **k)
    raise socket.gaierror("testte ağ kapalı")


@pytest.fixture(autouse=True)
def _ag_kapali(monkeypatch):
    for ad in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(ad, raising=False)
        monkeypatch.delenv(ad.lower(), raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", _agsiz)


@pytest.fixture(autouse=True)
def _fon_beklemesiz(monkeypatch):
    """29.12.2026: fon fiyatı 3 kez denenir; ağsız testte denemeler arası beklenmez."""
    from src import katilim_fonu
    monkeypatch.setattr(katilim_fonu, "BEKLE", 0)


@pytest.fixture(autouse=True)
def _resmi_veri_yalitim():
    from src import resmi_veri
    resmi_veri._BELLEK.clear()
    yield


@pytest.fixture(autouse=True)
def _tms29_yalitim(monkeypatch):
    from src import tms29
    monkeypatch.setattr(tms29, "_ENDEKS", None)
    monkeypatch.setattr(tms29, "yukle", lambda *a, **k: False)
    yield


@pytest.fixture(autouse=True)
def _kap_kapisi_yalitim(monkeypatch):
    """Liste kapısı günlük oran dosyasını (iş akışında gizli depodan gelir) okumasın: testler gerçek veriye bağlı olmasın."""
    from src import kap_denetimi
    asil = kap_denetimi.engelliler
    monkeypatch.setattr(kap_denetimi, "engelliler", lambda df=None: {} if df is None else asil(df))
    monkeypatch.setattr(kap_denetimi, "kar_degisimi", lambda kod: (False, None))
