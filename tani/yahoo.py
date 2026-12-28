"""Test dalı: Yahoo temettü (pay başına, bölünmeye göre düzeltilmiş) ve bölünme olayları, 2022'den beri: İş Yatırım'ın bağımsız denetimi."""
import gzip, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import yfinance as yf
from src import kap_denetimi as kd
def bir(k):
    for a in range(4):
        try:
            h = yf.Ticker(k + ".IS").history(start="2021-12-20", auto_adjust=False, actions=True)
            if len(h): return k, {"d": {str(t.date()): float(v) for t, v in h["Dividends"].items() if v}, "s": {str(t.date()): float(v) for t, v in h["Stock Splits"].items() if v}, "ilk": str(h.index[0].date())}
        except Exception as e: pass
        time.sleep(2 * (a + 1))
    return k, None
with ThreadPoolExecutor(4) as h: d = dict(h.map(bir, sorted(kd.depo_oku()["rapor"])))
Path("cikti2").mkdir(exist_ok=True); Path("cikti2/yahoo.json.gz").write_bytes(gzip.compress(json.dumps(d).encode()))
print(len(d), "bos", sum(v is None for v in d.values()), "temettulu", sum(bool(v and v["d"]) for v in d.values()))
