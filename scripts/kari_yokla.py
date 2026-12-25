import json, sys
sys.path.insert(0, ".")
from src import anlasma_kari as ak, kap_anlasma as ka, kap_denetimi as kd, tms29
ka.calistir(gun=31)
temiz, kuskulu, okunamayan = ka.buyukler(ka.oku())
print("TUFE", tms29.yuklu_mu() or tms29.yukle())
kodlar = sorted(set(temiz["kod"]))
o0 = ak.oranlar(kodlar, engelli={})
kd.topla(kodlar, sure_sn=1500)
o = ak.oranlar(kodlar, engelli={})
print("DEGISEN", [k for k in kodlar if o[k] != o0[k]])
print("SAYI", len(temiz), len(kuskulu), okunamayan)
for r in temiz.to_dict("records"):
    print("SATIR", json.dumps({k: (None if v != v else v) for k, v in r.items() if k != "baglam"} | {"kar": o[r["kod"]]}, ensure_ascii=False, default=str))
for r in kuskulu.to_dict("records"):
    print("DISARI", json.dumps({k: (None if v != v else v) for k, v in r.items() if k != "baglam"}, ensure_ascii=False, default=str))
