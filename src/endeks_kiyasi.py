"""İkinci başarı ölçütü (kullanıcı, 9 Ara 2026): ana hedef 6 ve 12 ayda enflasyonu açık farkla yenmek;
hedef tutmasa bile strateji BIST 100, BIST 50 ve BIST 30'dan iyi olmalı.

Ölçüm: her ayın ilk işlem gününde başlayan 6 ve 12 aylık pencereler (kayan, örtüşen). Her pencerede strateji
getirisi ile endeks getirisi karşılaştırılır (endeksler fiyat endeksi, temettü hariç; strateji de temettü hariç).
- Yendiği pencere oranı, ortalama ve ortanca fark (puan).
- Hedefi tutmadığı pencerelerde (6 ayda reel < %5, 12 ayda reel < %10) yendiği oran: "hedef tutmasa bile".
Ölçüt (önceden): her endeks ve iki ufuk için pencerelerin en az %60'ında yenmek ve ortalama farkın pozitif olması.

    from src import endeks_kiyasi as ek
    tablo = ek.kiyas(strateji, ek.endeksler(), tufe, bas, bit)
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

ENDEKSLER = {"BIST 100": "XU100", "BIST 50": "XU050", "BIST 30": "XU030"}
UFUKLAR = {"6 ay": (6, 0.05), "12 ay": (12, 0.10)}   # ay, enflasyon hedefi (reel)
ORAN_ESIK = 0.60


def endeksler(periyot: str = "10y") -> dict[str, pd.Series]:
    """BIST 100, 50 ve 30 kapanış serileri. Alınamayan endeks atlanır (uyarı yazılır)."""
    from src import veri

    sonuc = {}
    for ad, kod in ENDEKSLER.items():
        try:
            s = veri.endeks_gecmisi(kod, periyot)["Close"].dropna()
            s.index = pd.to_datetime(s.index).tz_localize(None) if getattr(s.index, "tz", None) else pd.to_datetime(s.index)
            if len(s) > 100:
                sonuc[ad] = s
        except Exception as e:
            print(f"[uyari] {kod}: {e}", file=sys.stderr)
    return sonuc


def _deger(s: pd.Series, t: pd.Timestamp) -> float | None:
    q = s[s.index <= t].dropna()
    return float(q.iloc[-1]) if len(q) else None


def pencereler(idx: pd.DatetimeIndex, bas: pd.Timestamp, bit: pd.Timestamp, ay: int) -> list[tuple]:
    """[bas, bit] içinde tamamlanan, her ayın başında başlayan `ay` aylık pencereler."""
    sonuc, t = [], pd.Timestamp(bas.year, bas.month, 1)
    if t < bas:
        t += pd.DateOffset(months=1)
    while t + pd.DateOffset(months=ay) <= bit + pd.Timedelta(days=1):
        a = idx[idx >= t]
        if len(a):
            sonuc.append((a[0], t + pd.DateOffset(months=ay) - pd.Timedelta(days=1)))
        t += pd.DateOffset(months=1)
    return sonuc


def kiyas(s: pd.Series, endeks: dict[str, pd.Series], tufe: pd.Series | None,
          bas: pd.Timestamp, bit: pd.Timestamp) -> pd.DataFrame:
    """Satır: (endeks, ufuk). Sütunlar oran/fark olarak (0.6 = %60)."""
    s = s.dropna()
    satirlar = []
    for ufuk, (ay, hedef) in UFUKLAR.items():
        pen = pencereler(s.index, bas, bit, ay)
        for ad, e in endeks.items():
            fark, tutmadi_fark = [], []
            for a, b in pen:
                s0, s1, e0, e1 = _deger(s, a), _deger(s, b), _deger(e, a), _deger(e, b)
                if None in (s0, s1, e0, e1) or e.index[0] > a or e.index[-1] < b - pd.Timedelta(days=10):
                    continue
                rs, re = s1 / s0 - 1, e1 / e0 - 1
                fark.append(rs - re)
                if tufe is not None:
                    t0, t1 = _deger(tufe, a), _deger(tufe, b)
                    if t0 and t1 and (1 + rs) / (t1 / t0) - 1 < hedef:
                        tutmadi_fark.append(rs - re)
            if not fark:
                continue
            f = np.array(fark)
            satirlar.append({
                "Endeks": ad, "Ufuk": ufuk, "Pencere": len(f), "Yendiği oran": float((f > 0).mean()),
                "Ortalama fark": float(f.mean()), "Ortanca fark": float(np.median(f)),
                "Hedefi tutmadığı pencere": len(tutmadi_fark),
                "Hedef tutmadığında yendiği oran": float(np.mean([x > 0 for x in tutmadi_fark])) if tutmadi_fark else np.nan,
                "Ölçüt": bool((f > 0).mean() >= ORAN_ESIK and f.mean() > 0),
            })
    return pd.DataFrame(satirlar)


def md(t: pd.DataFrame) -> str:
    if t is None or not len(t):
        return "Endeks verisi alınamadı."
    t = t.copy()
    yuzde = lambda v: "–" if v != v else f"%{v*100:.0f}"
    puan = lambda v: f"{v*100:+.1f} puan"
    for c in ("Yendiği oran", "Hedef tutmadığında yendiği oran"):
        t[c] = t[c].map(yuzde)
    for c in ("Ortalama fark", "Ortanca fark"):
        t[c] = t[c].map(puan)
    t["Ölçüt"] = t["Ölçüt"].map(lambda v: "✅" if v else "❌")
    return t.to_markdown(index=False)


def ozet(t: pd.DataFrame) -> str:
    """Tek cümle: kaç endeks-ufuk çiftinde ölçüt tuttu."""
    if t is None or not len(t):
        return "Endeks verisi alınamadı."
    n, ok = len(t), int(t["Ölçüt"].sum())
    return (f"{n} endeks-ufuk kıyasının {ok} tanesinde ölçüt tuttu "
            f"(pencerelerin en az %{ORAN_ESIK*100:.0f}'ında yenmek ve ortalama farkın pozitif olması).")
