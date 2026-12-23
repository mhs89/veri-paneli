import os, sys, time
sys.path.insert(0, os.getcwd())
from src import geri_alim as g
for no in sys.argv[1:]:
    try: m = g._indir(no)
    except Exception as e: print("HATA", no, e); continue
    p = g.coz(m); print("\n=====", no, {k: p[k] for k in ("kod", "karar", "bas", "bitis", "alim_nominal", "alim_tl", "alim_oran", "limit_tl", "islem", "eksik", "bitti")}); print(m[:2200]); print(" ... "); print(m[-1500:])
