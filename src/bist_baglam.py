"""BIST 100 "Neden düştü / yükseldi?" yanındaki bağlam göstergeleri (yalnız bilgi; Mustafa 14.12.2026).

Yabancı payı: BIST 100 üyelerinin piyasa değeri ağırlıklı yabancı payı (İş Yatırım tarama ekranı, evren).
1 aylık değişim, İş Yatırım'ın "yabancı oranı 1 ay değişimi" sütunundan (göreli %, yüzde puan değil) geri hesaplanır.
CDS: ücretsiz ve güvenilir güncel kaynak yok; gösterilmez, nedeni yazılır.
"""
from __future__ import annotations

import pandas as pd

CDS_NOTU = ("Türkiye 5 yıllık CDS: ücretsiz ve güvenilir güncel bir kaynak bulunamadı, bu yüzden gösterilmiyor. "
            "Risk algısı için Dolar/TL ve korku endeksi (VIX) satırlarına bakılabilir.")


def yabanci_payi(evren: pd.DataFrame | None) -> dict | None:
    """{'simdi', 'once', 'degisim_puan', 'n'} ya da veri yoksa None."""
    if evren is None or not {"yabanci_payi", "piyasa_degeri_mn_tl", "bist100"} <= set(evren.columns):
        return None
    d = evren[evren["bist100"].fillna(False).astype(bool)]
    yp = pd.to_numeric(d["yabanci_payi"], errors="coerce")
    pd_ = pd.to_numeric(d["piyasa_degeri_mn_tl"], errors="coerce")
    ok = yp.notna() & pd_.notna() & (pd_ > 0)
    if ok.sum() < 50:
        return None
    simdi = float((yp[ok] * pd_[ok]).sum() / pd_[ok].sum())
    sonuc = {"simdi": simdi, "once": None, "degisim_puan": None, "n": int(ok.sum())}
    if "yabanci_degisim_1a_puan" in d:
        c = pd.to_numeric(d["yabanci_degisim_1a_puan"], errors="coerce")
        ok2 = ok & c.notna() & (c > -100)
        if ok2.sum() >= 50:
            once_yp = yp[ok2] / (1 + c[ok2] / 100)
            # Ağırlık bugünkü piyasa değeri (1 ay önceki değer elde yok); yalnız yabancı payındaki değişimi gösterir
            once = float((once_yp * pd_[ok2]).sum() / pd_[ok2].sum())
            simdi2 = float((yp[ok2] * pd_[ok2]).sum() / pd_[ok2].sum())
            sonuc.update(once=once, degisim_puan=(simdi2 - once) * 100)
    return sonuc


def yabanci_payi_metni(y: dict | None) -> str | None:
    if not y:
        return None
    metin = f"BIST 100'de yabancı payı (piyasa değeri ağırlıklı, {y['n']} hisse): %{_v(y['simdi'] * 100)}"
    if y.get("degisim_puan") is not None:
        p = y["degisim_puan"]
        yon = "arttı" if p > 0.05 else "azaldı" if p < -0.05 else "değişmedi"
        metin += f"; son 1 ayda {_v(abs(p))} puan {yon}" if yon != "değişmedi" else "; son 1 ayda değişmedi"
    return metin + " (İş Yatırım)."


def _v(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")
