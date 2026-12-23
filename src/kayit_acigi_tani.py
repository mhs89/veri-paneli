"""Yalnız test dalı: canlı koşunun yazdığı tabloda satır var mı (hisse kodu yazmaz)."""
import json
from pathlib import Path
v = json.loads(Path("raporlar/izleme.json").read_text(encoding="utf-8"))
print(json.dumps({"tarih": v["tarih"], "kurallar": [k["kural"] for k in v["kurallar"]], "son": v["kurallar"][-1],
                  "kayitlar": sorted(p.name for p in Path("data/ileri_kayit").glob("kayit_*.json"))}, ensure_ascii=False))
