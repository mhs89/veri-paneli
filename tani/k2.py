"""Test dalı: İş Yatırım günlük fiyat + sermaye (borsadan çıkan kodlar dahil), Yahoo düzeltilmiş kapanış, BIST 100."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx, pandas as pd
from src import kap_anlasma as ka
C = Path("cikti"); C.mkdir(exist_ok=True)
ISY = "https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/HisseTekil"
def isy(kod):
    parca = []
    for a, b in ((2015, 2018), (2019, 2022), (2023, 2026)):
        def al():
            r = httpx.get(ISY, params={"hisse": kod, "startdate": f"01-01-{a}", "enddate": f"31-12-{b}"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status(); return r.json()["value"]
        parca += ka._yeniden(al, deneme=4, bekle=3); time.sleep(0.3)
    d = pd.DataFrame(parca)
    if d.empty: return d
    d = d.rename(columns={"HGDG_KAPANIS": "duz", "HG_KAPANIS": "ham", "SERMAYE": "sermaye", "PD": "pd"})
    d["gun"] = pd.to_datetime(d["HGDG_TARIH"], format="%d-%m-%Y")
    return d[["gun", "duz", "ham", "sermaye", "pd"]].drop_duplicates("gun").sort_values("gun").assign(kod=kod)
if sys.argv[1] == "endeks":
    import borsapy as bp, yfinance as yf
    from src import fonlar, tms29
    def g(s): s = s.set_axis(pd.to_datetime(s.index).tz_localize(None).normalize()).loc["2015-06-01":].dropna(); return s[~s.index.duplicated(keep="last")]
    xu, xt = g(ka._yeniden(lambda: bp.Index("XU100").history(start="2015-06-01"))["Close"]), g(fonlar.endeks_serisi("XU100", "2015-06-01"))
    pd.DataFrame({"fiyat": xu, "getiri": xt}).to_parquet(C / "endeks.parquet"); print("endeks", xu.index[0], xt.index[0], xt.index[-1])
    y = g(yf.Ticker("XU100.IS").history(start="2015-06-01")["Close"]); o = pd.DataFrame({"a": xu, "y": y}).dropna(); print("yahoo fark >%1 gün", int(((o.a / o.y - 1).abs() > .01).sum()), len(o))
    tms29.yukle(); (C / "tufe.json").write_text(json.dumps(tms29._ENDEKS))
    from src import resmi_veri as rv
    t = rv.tufe_serisi() if hasattr(rv, "tufe_serisi") else None; print("tufe", None if t is None else len(t))
    kod = sorted(json.loads(Path("tani/cikti/bulten.json").read_text())); out = []
    for i in range(0, len(kod), 60):
        p = kod[i:i + 60]
        for _ in range(3):
            d = yf.download([k + ".IS" for k in p], start="2015-12-01", auto_adjust=False, progress=False, threads=4)
            if len(d) and "Adj Close" in d: break
            time.sleep(20)
        a = d["Adj Close"]; a.columns = [c[:-3] for c in a.columns]; out.append(a); time.sleep(1)
    y = pd.concat(out, axis=1); y.index = pd.to_datetime(y.index).tz_localize(None).normalize(); y = y.dropna(how="all", axis=1); y.to_parquet(C / "yahoo.parquet"); print("yahoo", y.shape)
else:
    i, n = int(sys.argv[1]), int(sys.argv[2]); hata = []
    kod = sorted(json.loads(Path("tani/cikti/bulten.json").read_text()))[i::n]
    def al(k):
        try: return isy(k)
        except Exception as e: hata.append(f"{k} {type(e).__name__}"); return pd.DataFrame()
    with ThreadPoolExecutor(3) as h: s = dict(zip(kod, h.map(al, kod)))
    pd.concat([x for x in s.values() if len(x)]).to_parquet(C / f"isy_{i}.parquet")
    print("istenen", len(kod), "bos", [k for k, x in s.items() if not len(x)], "hata", hata)
