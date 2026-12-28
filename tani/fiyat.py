import gzip, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src import ortak_para as op
def bir(k):
    for a in range(4):
        try:
            p = op.piyasa_fiyati(k, "2022-01-01")
            if p: return k, {g: v for i, (g, v) in enumerate(sorted(p.items())) if i % 3 == 0}
        except Exception: pass
        time.sleep(2 * (a + 1))
    return k, None
with ThreadPoolExecutor(4) as h: d = dict(h.map(bir, json.loads(Path("tani/ga_kod.json").read_text())))
Path("cikti2").mkdir(exist_ok=True); Path("cikti2/fiyat.json.gz").write_bytes(gzip.compress(json.dumps(d).encode()))
print(len(d), "bos", sum(not v for v in d.values()))
