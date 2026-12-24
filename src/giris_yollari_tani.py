"""Giriş yolları karşılaştırması: yalnız veri tanısı (dal claude/giris-yollari, birleştirilmez). Getiri hesaplamaz."""
from __future__ import annotations

import json
import urllib.request

import pandas as pd

from src import evds


def ozet(ad, s):
    s = pd.Series(s).dropna()
    b = s.index.to_series().diff().dt.days.max() if len(s) > 1 else None
    print(f"{ad}: {len(s)} gözlem, {s.index[0]:%Y-%m-%d} .. {s.index[-1]:%Y-%m-%d}, en uzun boşluk {b} gün" if len(s) else f"{ad}: BOŞ")


def dene(ad, fn):
    try:
        ozet(ad, fn())
    except Exception as e:
        print(f"{ad}: {type(e).__name__}: {str(e)[:120]}")


def duz(s):
    s = s.copy()
    i = pd.DatetimeIndex(pd.to_datetime(s.index))
    s.index = i.tz_localize(None) if i.tz is not None else i
    return s


def grup_ara():
    k = evds.anahtar()
    for taban in evds.ADRESLER:
        try:
            istek = urllib.request.Request(taban + "datagroups/mode=0&type=json", headers={"key": k, "User-Agent": "veri-paneli"})
            g = json.loads(urllib.request.urlopen(istek, timeout=60).read().decode())
            for x in g:
                ad = str(x.get("DATAGROUP_NAME", ""))
                if any(w in ad.upper() for w in ("BIST", "BORSA", "İMKB", "IMKB", "GECELİK", "POLİTİKA", "TCMB FAİZ", "FON GETİRİ", "MEVDUAT FAİZ")) or "faiz oran" in ad.lower():
                    print("  grup", x.get("DATAGROUP_CODE"), ad[:90], x.get("START_DATE"), x.get("END_DATE"))
            return
        except Exception as e:
            print("grup", taban[:30], type(e).__name__, str(e)[:80])


def main():
    for kod in ("TP.PY.P02.1H", "TP.PY.P01.1H", "TP.PY.P01.ON", "TP.PY.P02.ON", "TP.PY.P06.ON", "TP.APIFON4", "TP.TRY.MT06", "TP.TRY.MT02",
                "TP.MK.F.BILESIK", "TP.MK.G.BILESIK", "TP.MK.F.BANKA", "TP.MK.F.SINAI"):
        dene(f"EVDS {kod}", lambda: evds.cek({"x": kod}, bas="01-01-2002")["x"])
    grup_ara()
    import borsapy as bp
    import yfinance as yf

    from src import katilim_fonu
    for e in ("XU100", "XU030", "XBANK", "XUSIN", "XU030_CFNNTLTL", "XU100_CFNNTLTL", "XBANK_CFNNTLTL", "XUSIN_CFNNTLTL"):
        dene(f"TV {e} günlük", lambda: duz(bp.Index(e).history(start="1997-01-01")["Close"]))
        dene(f"TV {e} haftalık", lambda: duz(bp.Index(e).history(start="1997-01-01", interval="1wk")["Close"]))
    for e in ("XU100.IS", "XU030.IS", "XBANK.IS", "XUSIN.IS", "DJIST.IS", "ZPX30.IS"):
        dene(f"Yahoo {e}", lambda: duz(yf.Ticker(e).history(start="1997-01-01", auto_adjust=False)["Close"]))
    for f in ("KTV", "HBU", "TI2", "PPG"):
        dene(f"TEFAS {f}", lambda: katilim_fonu._gecmis(f, "2002-01-01"))


if __name__ == "__main__":
    main()
