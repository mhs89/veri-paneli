"""Test dalı: her hissenin 2021 ve 2022 yıl sonu raporu (kb.ozetle)."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src import kap_bilanco as kb, kap_denetimi as kd
i, n = int(sys.argv[1]), int(sys.argv[2])
l, son = json.loads(Path("cikti/liste.json").read_text()), kd.depo_oku()["rapor"]
isler = [(k, y) for k in sorted(son) for y in (2021, 2022)][i::n]
def bir(x):
    k, y = x
    nit = ((son[k] or {}).get("son") or {}).get("nitelik")
    ad = sorted(((v[2], int(no)) for no, v in l.get(k, {}).items() if [v[0], v[1]] == [y, 4]), reverse=True)
    out = []
    for gun, no in ad[:4]:
        try:
            o = kd.dene(lambda: kb.indir(str(no)))
        except Exception as e:
            out.append({"no": no, "gun": gun, "hata": str(e)[:80]}); continue
        out.append({"no": no, "gun": gun, "o": o})
        if o and o["nitelik"] == nit: break
    return f"{k}|{y}", out
t = time.time()
with ThreadPoolExecutor(2) as h: d = dict(h.map(bir, isler))
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/y_{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print(len(d), "bos", sum(not v for v in d.values()), "hata", sum("hata" in o for v in d.values() for o in v), round(time.time() - t))
