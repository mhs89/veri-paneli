import sys, json, time
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import kap_denetimi as kd
t = time.time(); b = date.today(); l = kd.liste_guncelle({}, b - timedelta(days=kd.GERIYE), b)
Path("kap_liste.json").write_text(json.dumps(l)); print("kod", len(l), "rapor", sum(map(len, l.values())), round(time.time() - t), "sn", l.get("GRSEL"), l.get("KTLEV"), l.get("TRALT"))
