"""Test dalı: İş Yatırım temettü + sermaye artırımı kayıtları (ham); süre bütçeli."""
import gzip, json, sys, time
from pathlib import Path
from src import kap_denetimi as kd
from borsapy._providers.isyatirim import get_isyatirim_provider
i, n = int(sys.argv[1]), int(sys.argv[2])
kodlar = sorted(kd.depo_oku()["rapor"])[i::n]
p, d, t = get_isyatirim_provider(), {}, time.time()
def bir(k):
    for a in range(3):
        try: return p._parse_sermaye_response(p._fetch_sermaye_data(k))
        except Exception as e: h = str(e)[:120]; time.sleep(1 + 2 * a)
    return {"hata": h}
for j, k in enumerate(kodlar):
    if time.time() - t > 1200: break
    d[k] = bir(k)
    if j in (0, 5, 40): print(j, k, round(time.time() - t), str(d[k])[:300], flush=True)
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/isy_{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print("isy", len(d), "/", len(kodlar), "hata", sum(isinstance(v, dict) for v in d.values()), "bos", sum(v == [] for v in d.values()), round(time.time() - t))
