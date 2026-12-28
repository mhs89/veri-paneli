"""Test dalı: 'Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim' formlarının metni; iş 0-1 önce eksik haftaları yeniden sorar."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src import kap_anlasma as ka
KONU = "Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim"
i, n = int(sys.argv[1]), int(sys.argv[2])
L = {}
for f in Path("tani/cikti").glob("b_*.json.gz"):
    for x in json.loads(gzip.decompress(f.read_bytes()))["l"]: L[x[0]] = x
nolar = sorted((no for no, x in L.items() if x[3] == KONU), key=int)[i::n]
def bir(no):
    try: return no, ka.bildirim_metni(ka._getir(no))
    except Exception as e: return no, None
t = time.time()
with ThreadPoolExecutor(2) as h: d = dict(h.map(bir, nolar))
for no in [k for k, v in d.items() if not v]:
    time.sleep(2); d[no] = bir(no)[1]
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/f_{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print(len(d), "bos", sum(not v for v in d.values()), round(time.time() - t))
