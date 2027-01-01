"""Test dalı: her hissenin 2005'ten beri günlük fiyatı; bölünme düzeltmesi sınaması (Yahoo ve İş Yatırım kaydı)."""
import contextlib, gzip, io, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd
from src import dolar_fiyat as df_, kap_denetimi as kd, piyasa, veri
i, n = int(sys.argv[1]), int(sys.argv[2])
kodlar = sorted(kd.depo_oku()["rapor"])[i::n]
import borsapy as bp, yfinance as yf
def dene(fn, kez=3):
    for a in range(kez):
        try: return fn()
        except Exception as e: son = e; time.sleep(2 * (a + 1))
    raise son
def haftalik(s): return s.groupby(s.index.to_period("W-SUN")).tail(1)
def bir(kod):
    o = {}
    try:
        ham = veri._standartlastir(dene(lambda: bp.Ticker(kod).history(start=df_.BAS, interval="1d")))
        y = io.StringIO()
        with contextlib.redirect_stderr(y): d = veri.kurumsal_islem_duzelt(ham, kod)
        o["duz"] = y.getvalue().strip().splitlines()
        s = haftalik(d["Close"].dropna()); o["n"] = len(d)
        o["hafta"] = [[f"{t:%Y-%m-%d}", round(float(v), 6)] for t, v in s.items()]
        g = d["Close"] / d["Close"].shift(1); bosluk = pd.Series(d.index, index=d.index).diff().dt.days
        o["buyuk"] = [[f"{t:%Y-%m-%d}", round(float(v), 3), int(bosluk[t])] for t, v in g.items() if v < .8 or v > 1.25]
    except Exception as e: o["hata"] = f"{type(e).__name__}: {str(e)[:80]}"
    try:
        h = dene(lambda: yf.Ticker(kod + ".IS").history(start=df_.BAS, auto_adjust=False), 2)
        yy = haftalik(veri._standartlastir(h)["Close"].dropna())
        o["yahoo"] = [[f"{t:%Y-%m-%d}", round(float(v), 6)] for t, v in yy.items()]
    except Exception as e: o["yhata"] = f"{type(e).__name__}: {str(e)[:80]}"
    return kod, o
with ThreadPoolExecutor(3) as h: d = dict(h.map(bir, kodlar))
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/f_{i}.json.gz").write_bytes(gzip.compress(json.dumps(d).encode()))
if i == 0:
    u = {}
    for ad, fn in (("fx", lambda: df_.kur()), ("canli", lambda: piyasa._canlidoviz("USD", baslangic=df_.BAS)),
                   ("yahoo", lambda: piyasa._gunluk(yf.Ticker("USDTRY=X").history(start=df_.BAS)))):
        try:
            s = dene(fn); u[ad] = {"kaynak": s.attrs.get("kaynak"), "s": [[f"{t:%Y-%m-%d}", round(float(v), 5)] for t, v in s.items()]}
        except Exception as e: u[ad] = {"hata": str(e)[:100]}
    Path("cikti2/kur.json.gz").write_bytes(gzip.compress(json.dumps(u).encode()))
print("hata", sum("hata" in v for v in d.values()), "yhata", sum("yhata" in v for v in d.values()), len(d))
