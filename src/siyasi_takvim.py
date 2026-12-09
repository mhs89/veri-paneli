"""Siyasi ve piyasa olayları takvimi: yaklaşan olaylar ve geçmiş olayların piyasaya etkisi.

    from src import siyasi_takvim as st
    st.olaylar()                 # config/makro.yaml -> siyasi_takvim
    st.yaklasan(gun=180)         # bugünden sonraki olaylar
    st.etki_tablosu(seriler)     # her olay için BIST 100 / altın: olaydan 1 ay önce -> 1 ve 3 ay sonra
    st.koruma_pencereleri(once=30, sonra=30)  # seçimlerin çevresi (geçmiş testte kullanılır)
TCMB ve Fed toplantıları ekonomik takvimden (src/makro.py) gelir.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml

KOK = Path(__file__).resolve().parent.parent
TUR_ADI = {"secim": "Seçim", "kriz": "Kriz", "politika": "Politika değişimi"}


def olaylar() -> list[dict]:
    ayar = yaml.safe_load((KOK / "config" / "makro.yaml").read_text(encoding="utf-8")) or {}
    return [{**o, "tarih": pd.Timestamp(o["tarih"])} for o in ayar.get("siyasi_takvim", [])]


def yaklasan(gun: int = 180, bugun: date | None = None) -> list[dict]:
    b = pd.Timestamp(bugun or date.today())
    return [o for o in olaylar() if b <= o["tarih"] <= b + pd.Timedelta(days=gun)]


def _degisim(s: pd.Series, t1: pd.Timestamp, t2: pd.Timestamp) -> float | None:
    s = s.dropna()
    a, b = s[s.index <= t1], s[s.index <= t2]
    if a.empty or b.empty or t2 > s.index[-1]:
        return None
    return float(b.iloc[-1] / a.iloc[-1] - 1)


def etki_tablosu(seriler: dict[str, pd.Series], liste: list[dict] | None = None,
                 bitis: pd.Timestamp | None = None) -> pd.DataFrame:
    """Her olay için: olaydan 1 ay önceden olaya, olaydan 1 ay ve 3 ay sonrasına değişim."""
    satirlar = []
    for o in liste if liste is not None else olaylar():
        t = o["tarih"]
        if bitis is not None and t > bitis:
            continue
        r = {"Tarih": f"{t:%d.%m.%Y}", "Tür": TUR_ADI.get(o["tur"], o["tur"]), "Olay": o["ad"]}
        for ad, s in seriler.items():
            r[f"{ad}: 1 ay önce→olay"] = _degisim(s, t - pd.Timedelta(days=30), t)
            r[f"{ad}: olay→1 ay"] = _degisim(s, t, t + pd.Timedelta(days=30))
            r[f"{ad}: olay→3 ay"] = _degisim(s, t, t + pd.Timedelta(days=91))
        if any(v is not None for k, v in r.items() if "→" in k):
            satirlar.append(r)
    return pd.DataFrame(satirlar)


def koruma_pencereleri(once: int = 30, sonra: int = 30, turler: tuple = ("secim",)) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Önceden bilinen olayların (seçim) çevresi: bu aralıkta yeni alım yok, eldekiler nakde/altına."""
    return [(o["tarih"] - pd.Timedelta(days=once), o["tarih"] + pd.Timedelta(days=sonra))
            for o in olaylar() if o["tur"] in turler]


def yaklasan_metni(gun: int = 180) -> str:
    y = yaklasan(gun)
    if not y:
        return (f"Önümüzdeki {gun} günde takvimde bilinen seçim veya siyasi olay yok. Erken seçim tartışması, "
                "siyasi davalar ve TCMB/Fed kararları ayrıca izlenmeli.")
    return "\n".join(f"- {o['tarih']:%d.%m.%Y}: {o['ad']} ({TUR_ADI.get(o['tur'], o['tur'])})" for o in y)
