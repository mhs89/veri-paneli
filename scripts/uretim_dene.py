"""Günlük işin gerçek yolu: 12 hissenin dipnotu yeniden okunur (ilk taramayla aynı çıkmalı), yatırım takvimi 6 günlük."""
import json
from src import doviz_borcu as dv, kap_yatirim as ky
ilk = dv.kayit_oku()
import random; random.seed(7)
SEC = ["TCELL", "KOTON"] + random.sample(sorted(k for k, x in ilk["hisse"].items() if x["tl"]), 40)
d = json.loads(json.dumps(ilk))
for k in SEC: d["hisse"].pop(k, None)
dv.DOSYA.parent.mkdir(exist_ok=True); dv.DOSYA.write_text(json.dumps(d))
dv.main()
y = json.loads(dv.DOSYA.read_text())["hisse"]
for k in SEC:
    a, b = y.get(k) or {}, ilk["hisse"][k]
    if a.get("tl") != b["tl"] or k in ("TCELL", "KOTON"): print("FARK" if a.get("tl") != b["tl"] else "aynı", k, a, b)
print("bakılan", len(SEC), "okunan", sum(k in y for k in SEC))
