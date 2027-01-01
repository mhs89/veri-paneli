"""Test dalı: önceki çeyreğin KAP raporları -> toparlanma kaydı parçası."""
import json, sys, time
from pathlib import Path
from src import kap_bilanco as kb, kap_denetimi as kd, tms29, toparlanma as tp
i, n = int(sys.argv[1]), int(sys.argv[2])
assert tms29.yukle()
kap = kd.depo_oku(); kodlar = sorted(kap["rapor"])[i::n]
def indir(no): time.sleep(.5); return kd._duzelt(kd.dene(lambda: kb.indir(no)))
d = tp.guncelle({}, kap, indir, tms29.carpan, kodlar, sayfa=300)
Path("cikti2").mkdir(exist_ok=True); Path(f"cikti2/c_{i}.json").write_text(json.dumps(d))
Path("cikti2/tufe.json").write_text(json.dumps(tms29._ENDEKS))
print(len(d["c"]), sum(v.get("yok", False) for k in d["c"].values() for v in k.values()))
