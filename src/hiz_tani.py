import time, sys
import borsapy as bp
def s(ad, fn):
    t = time.monotonic()
    try: r = fn()
    except Exception as e: r = f"{type(e).__name__}: {str(e)[:120]}"
    print(f"{ad}: {time.monotonic()-t:.1f} sn, {r}", flush=True)
from src import evren
for o in list(evren.OLCUTLER)[:4]:
    s("ekran " + o, lambda: len(evren._ekran(o)))
s("üyeler", lambda: len(evren.endeks_uyeleri("XU100")))
for k in ("AKBNK", "THYAO", "BIMAS", "SISE"):
    s("fiyat 2020+ " + k, lambda: len(bp.Ticker(k).history(start="2024-01-01", interval="1d")))
from src import toplam_getiri as tg
s("temettülü AKBNK", lambda: len(tg._Temettulu(bp.Ticker("AKBNK")).history(start="2024-01-01", interval="1d")))
s("8 hisse toplam", lambda: [len(x) if hasattr(x, "__len__") else None for x in tg.uzun_veri_toplam(["AKBNK","THYAO","BIMAS","SISE","GARAN","TCELL","ASELS","KCHOL"], "2024-01-01")])
