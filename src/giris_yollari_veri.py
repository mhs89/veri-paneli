"""Giriş yolları karşılaştırmasının verisi ve veri kontrolleri (dal claude/giris-yollari, birleştirilmez). Yol getirisi hesaplamaz.

    python -m src.giris_yollari_veri   -> data/giris_yollari/veri.pkl + kontrol satırları (biri kalırsa çıkış 1)
"""
from __future__ import annotations

import json
import pickle
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src import evds

DEPO = Path(__file__).resolve().parent.parent / "data" / "giris_yollari"
# 1 haftalık repo faizi (politika faizi) 2010-2018: EVDS kotasyon serisi bu yılları vermiyor; TCMB kararlarından, BIS ay sonu serisiyle sınanır (K6)
REPO = {"2010-05-20": 7.0, "2010-12-17": 6.5, "2011-01-21": 6.25, "2011-08-05": 5.75, "2012-12-19": 5.5, "2013-04-17": 5.0,
        "2013-05-17": 4.5, "2014-01-29": 10.0, "2014-05-23": 9.5, "2014-06-25": 8.75, "2014-07-18": 8.25, "2015-01-21": 7.75,
        "2015-02-25": 7.5, "2016-11-25": 8.0, "2018-06-01": 16.5, "2018-06-08": 17.75}
TEKNIK = pd.Timestamp("2010-05-20")   # politika faizi gecelik borçlanmadan 1 haftalık repoya geçti: artış sayılmaz


def duz(s: pd.Series) -> pd.Series:
    i = pd.DatetimeIndex(pd.to_datetime(s.index))
    s = pd.Series(pd.to_numeric(s, errors="coerce").to_numpy(), index=(i.tz_localize(None) if i.tz is not None else i).normalize()).dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def parcali(kod: str, bas: int, adim: int = 2) -> pd.Series:
    """EVDS bir yanıtta en çok 1000 satır verir: parça parça istenir, gelmeyen parça yeniden denenir."""
    def al(y):
        for d in range(4):
            x = evds.cek({"x": kod}, bas=f"01-01-{y}", bit=f"31-12-{y + adim - 1}")
            if x is not None:
                return x["x"].dropna()
            time.sleep(1 + 2 * d)
        return None
    with ThreadPoolExecutor(6) as h:
        p = [x for x in h.map(al, range(bas, 2027, adim)) if x is not None and len(x)]
    return duz(pd.concat(p)) if p else pd.Series(dtype=float)


def indir() -> dict:
    import borsapy as bp
    import yfinance as yf

    from src import katilim_fonu
    v: dict = {}
    ev = {"borclanma": ("TP.PY.P01.ON", 1999, 2), "repo": ("TP.PY.P02.1H", 2018, 2), "fonlama": ("TP.APIFON4", 2011, 2),
          "bis": ("TP.BISPOLFAIZ.TUR", 2002, 30), "mevduat": ("TP.TRY.MT06", 2002, 6), "tufe03": ("TP.FG.J0", 2003, 30),
          "tufe25": ("TP.TUKFIY2025.GENEL", 2005, 30), "x100_f": ("TP.MK.F.BILESIK", 2001, 2), "x100_g": ("TP.MK.G.BILESIK", 2001, 2),
          "sin_f": ("TP.MK.F.SINAI", 2001, 2), "sin_g": ("TP.MK.G.SINAI", 2001, 2), "mali_f": ("TP.MK.F.MALI", 2001, 2),
          "mali_g": ("TP.MK.G.MALI", 2001, 2)}
    with ThreadPoolExecutor(3) as h:
        for k, s in zip(ev, h.map(lambda a: parcali(*a), ev.values())):
            v[k] = s
    for ad, e in (("tv_x100", "XU100"), ("tv_x30", "XU030"), ("tv_bank", "XBANK"), ("tv_sin", "XUSIN"), ("tv_x30_g", "XU030_CFNNTLTL"),
                  ("tv_bank_g", "XBANK_CFNNTLTL"), ("tv_x100_g", "XU100_CFNNTLTL")):
        v[ad] = duz(bp.Index(e).history(start="2001-01-01")["Close"])
    for ad, e in (("y_x30", "XU030.IS"), ("y_bank", "XBANK.IS")):
        v[ad] = duz(yf.Ticker(e).history(start="2001-01-01", auto_adjust=False)["Close"])
    v["ktv"] = duz(katilim_fonu._gecmis("KTV", "2002-01-01"))
    return v


def politika(v: dict) -> pd.Series:
    """TCMB'nin politika faizi: 20.05.2010'a kadar gecelik borçlanma, sonra 1 haftalık repo."""
    a = v["borclanma"][v["borclanma"].index < TEKNIK]
    b = pd.Series({pd.Timestamp(t): x for t, x in REPO.items()})
    c = v["repo"][v["repo"].index >= pd.Timestamp("2018-09-14")]
    s = pd.concat([a, b, c]).sort_index()
    return s[s.diff().abs().fillna(1) > 1e-9]


def grup_ara(kelimeler=("TÜKETİCİ FİYAT", "TÜKETICI", "Tüketici")):
    for taban in evds.ADRESLER:
        try:
            def ist(yol):
                i = urllib.request.Request(taban + yol, headers={"key": evds.anahtar(), "User-Agent": "veri-paneli"})
                return json.loads(urllib.request.urlopen(i, timeout=60).read().decode())
            for x in ist("datagroups/mode=0&type=json"):
                if any(w in str(x.get("DATAGROUP_NAME", "")) for w in kelimeler):
                    print("  grup", x["DATAGROUP_CODE"], x["DATAGROUP_NAME"][:80], x.get("START_DATE"), x.get("END_DATE"))
                    if int(str(x.get("START_DATE", "01-01-2020"))[-4:]) < 2003:
                        for y in ist(f"serieList/type=json&code={x['DATAGROUP_CODE']}")[:2]:
                            print("     ", y["SERIE_CODE"], y["SERIE_NAME"][:80], y.get("START_DATE"), y.get("END_DATE"))
            return
        except Exception as e:
            print(type(e).__name__, str(e)[:80])


def main() -> int:
    grup_ara()
    v = indir()
    DEPO.mkdir(parents=True, exist_ok=True)
    pickle.dump(v, open(DEPO / "veri.pkl", "wb"))
    for k, s in v.items():
        b = s.index.to_series().diff().dt.days
        print(f"{k}: {len(s)} {s.index[0]:%Y-%m-%d}..{s.index[-1]:%Y-%m-%d} boşluk {b.max():.0f} ({b.idxmax():%Y-%m-%d}), en büyük günlük değişim %{100 * s.pct_change().abs().max():.1f}" if len(s) > 1 else f"{k}: {len(s)}")
    p = politika(v)
    print("politika", " ".join(f"{t:%y%m%d}:{x:g}" for t, x in p.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
