import faulthandler, time, runpy
from src import resmi_veri
t = time.time(); x = resmi_veri.tufe("2018-01-01"); print(f"TUFE {time.time()-t:.0f} sn, {None if x is None else (len(x), x.attrs.get('kaynak'))}", flush=True)
faulthandler.dump_traceback_later(150, repeat=True)
t = time.time()
try: runpy.run_module("src.fonlar", run_name="__main__")
finally: print(f"FONLAR {time.time()-t:.0f} sn", flush=True)
