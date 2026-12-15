"""Adil değer hesaplarında fiyat tutarlılığı (eder_denetimi, 15.12.2026).

Sorun: evrendeki çarpanlar (F/K, PD/DD, FD/FAVÖK) bir fiyatla hesaplanır, adil değer bölümü ise başlıktaki anlık
fiyatı kullanır. Çarpan dünün fiyatıyla, fiyat bugünün fiyatıyla alınınca "adil fiyat = fiyat × hedef / çarpan"
iki fiyatın oranı kadar kayar (KTLEV, 14.12.2026: yalnız finans şirketlerinde düzeltilmişti; finans dışı hisselerde ve
"Diğer modeller"de aynı hata sürüyordu).

Hangi fiyat:
  - ekran fiyatı: İş Yatırım tarama ekranının kapanışı (`kapanis_isy`); yoksa hedef / (1 + potansiyel).
    Evrendeki piyasa değeri (`piyasa_degeri_mn_tl`) bu fiyatladır.
  - oran fiyatı: oranları bizim hesapladığımız hisselerde (oran_kaynak = 'hesap') o hesabın kullandığı piyasa değeri
    (`oran_pd_tl`, data/oranlar.csv sabah koşusu) / pay sayısı; pay sayısı = ekran piyasa değeri / ekran fiyatı.
    İş Yatırım oranı kullanılan hissede oran fiyatı = ekran fiyatı.
Ölçek 0,5–2 dışındaysa (bir günde imkânsız hareket: veri hatası) ölçeklenmez.
"""
from __future__ import annotations

import numpy as np

OLCEK_ALT, OLCEK_UST = 0.5, 2.0


def _sayi(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) or np.isinf(v) or v <= 0 else v


def _al(r, k):
    try:
        return r.get(k)
    except Exception:
        return None


def ekran_fiyati(r) -> float | None:
    f = _sayi(_al(r, "kapanis_isy"))
    if f:
        return f
    h, p = _sayi(_al(r, "hedef_isy")), _al(r, "potansiyel_isy")
    try:
        p = float(p)
    except (TypeError, ValueError):
        return None
    return h / (1 + p) if h and not np.isnan(p) and p > -1 else None


def oran_fiyati(r) -> float | None:
    ekran = ekran_fiyati(r)
    if ekran is None:
        return None
    if _al(r, "oran_kaynak") == "hesap":
        pd_oran, pd_simdi = _sayi(_al(r, "oran_pd_tl")), _sayi(_al(r, "piyasa_degeri_mn_tl"))
        if pd_oran and pd_simdi:
            return ekran * pd_oran / (pd_simdi * 1e6)
    return ekran


def _guvenli(v: float | None) -> float:
    return v if v is not None and OLCEK_ALT <= v <= OLCEK_UST else 1.0


def olcekler(r, fiyat: float | None) -> tuple[float, float]:
    """(çarpan ölçeği, piyasa değeri ölçeği): çarpan × ilk = bugünkü fiyatla çarpan; piyasa değeri × ikinci = bugünkü
    piyasa değeri. Bilinmiyorsa 1."""
    if not _sayi(fiyat):
        return 1.0, 1.0
    of, ef = oran_fiyati(r), ekran_fiyati(r)
    return _guvenli(fiyat / of if of else None), _guvenli(fiyat / ef if ef else None)
