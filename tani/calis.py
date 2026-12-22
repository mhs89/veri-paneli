import re, collections, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
from src import kap_anlasma as ka, kap_bilanco as kb
m = httpx.get(kb.URL.format(no=1693431), headers=ka.BASLIK, timeout=30, follow_redirects=True).text
r = kb.ayristir(m); print("BICIM", r["bicim"], {k: (len(t["satirlar"]), t["sutunlar"]) for k, t in r["tablolar"].items()})
for rol, t in r["tablolar"].items():
    if rol[0] == "3" or rol[:2] == "21":
        for a, v in t["satirlar"].items():
            if any(v): print(" ", rol, a, v)
d = m
for a, b in kb._KACIS: d = d.replace(a, b)
print("ROL", collections.Counter(re.sub(r"\d+", "N", x) for x in re.findall(r'<tr class="([^"]*)"', d)).most_common(6))
