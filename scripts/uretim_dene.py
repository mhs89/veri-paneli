"""Günlük işin gerçek yolu: 12 hissenin dipnotu yeniden okunur (ilk taramayla aynı çıkmalı), yatırım takvimi 6 günlük."""
import json
from src import doviz_borcu as dv, kap_yatirim as ky
ilk = dv.kayit_oku()
SEC = ["TTKOM", "SISE", "FROTO", "ASELS", "TCELL", "ISSEN", "THYAO", "KOTON", "DAGI", "EGSER", "METEN", "KRDMD"]
d = json.loads(json.dumps(ilk))
for k in SEC: d["hisse"].pop(k, None)
dv.DOSYA.parent.mkdir(exist_ok=True); dv.DOSYA.write_text(json.dumps(d))
dv.main()
y = json.loads(dv.DOSYA.read_text())["hisse"]
for k in SEC: print(k, y.get(k), "ilk", ilk["hisse"].get(k))
t = ky.oku(); t["tarih"] = "2026-12-22"; t["okunamayan"] = {}
son = [n for v in t["kayit"].values() for n in v]; t["okunan"] = t["okunan"][:-40]
ky.DOSYA.write_text(json.dumps(t)); ky.main()
s = ky.oku(); print(s["tarih"], len(s["okunan"]), len(s["okunamayan"]), [(k, x["tarih"], x["hedef"]) for k, v in s["kayit"].items() for x in v if x["tarih"] >= "2026-12-21"])
