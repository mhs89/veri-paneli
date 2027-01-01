"""Test dalı: İş Yatırım'ın bütün sermaye hareketi kaydı (bedelsiz, bedelli; tarih ve oran)."""
import gzip, json
from datetime import datetime
from pathlib import Path
from src import kap_denetimi as kd, ortak_para as op
al, out = op._isy(), {}
for k in sorted(kd.depo_oku()["rapor"]):
    try: r = al(k)
    except Exception as e: out[k] = str(e)[:60]; continue
    out[k] = [[datetime.fromtimestamp((x.get("SHHE_TARIH") or 0) / 1000, op.TR).date().isoformat(), x.get("SHT_KODU")] + [
        {a: v for a, v in x.items() if "TARIH" not in a and a.startswith("SHHE") and isinstance(v, (int, float)) and v}] for x in r if (x.get("SHHE_TARIH") or 0) > 0 and x.get("SHT_KODU") != "04"]
Path("cikti2").mkdir(exist_ok=True); Path("cikti2/sermaye.json.gz").write_bytes(gzip.compress(json.dumps(out).encode()))
print(len(out), sum(isinstance(v, str) for v in out.values()))
