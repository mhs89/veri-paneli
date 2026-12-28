"""Test dalı: her şirketin her çeyrekteki son geri alım bildiriminin metni (bildirim, programın bütün alımlarını yeniden listeler)."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx
from src import geri_alim as g, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
VAR = {k for f in Path("tani/cikti").glob("ga_*.json.gz") for k, v in json.loads(gzip.decompress(f.read_bytes())).items() if v}
nolar = [x for x in json.loads(Path("tani/ga_no.json").read_text()) if x not in VAR][i::n]
def bir(no):
    for a in range(3):
        try:
            m = g.govde(httpx.get(ka.KAP_URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True).text)
            if m: return no, m
        except Exception: pass
        time.sleep(1.5 * (a + 1))
    return no, None
with ThreadPoolExecutor(2) as h: d = dict(h.map(bir, nolar))
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/ga_{sys.argv[3]}{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print(len(d), "bos", sum(not v for v in d.values()))
