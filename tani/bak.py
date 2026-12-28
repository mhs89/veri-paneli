import gzip, sys, time
from pathlib import Path
import httpx
from src import kap_anlasma as ka
Path("tani/cikti").mkdir(exist_ok=True)
for no in sys.argv[1:]:
    t = time.time()
    for a in range(5):
        try: r = httpx.get(ka.KAP_URL.format(no=no), headers=ka.BASLIK, timeout=40, follow_redirects=True); break
        except Exception as e: print(no, str(e)[:80])
    print(no, r.status_code, len(r.text), "Güncelleme mi" in r.text, round(time.time() - t, 1), flush=True)
    Path(f"tani/cikti/ham_{no}.html.gz").write_bytes(gzip.compress(r.text.encode()))
