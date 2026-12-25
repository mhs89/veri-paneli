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
from src import sirket_raporu as sr, temel_ozet as to
for k in kodlar:   # bağımsız kaynak: İş Yatırım'ın çeyreklik tablosu
    try:
        gs = to.gelir_serileri(sr.temel_tablolar(k, False).get("gelir")); x = gs.iloc[-1]
        yy = lambda a, b: None if not x.get(b) or x.get(a) != x.get(a) else round(x[a] / x[b], 4)
        print("KIYAS", k, gs.index[-1], "isyatirim 12a", yy("brut_kar_yillik", "satis_yillik"), "ceyrek", yy("brut_kar", "satis"), "esas12", x.get("esas_faaliyet_yillik"),
              "| kap", {a: b for a, b in o[k].items() if a in ("ana", "neden", "zarar", "kisa_ay")})
    except Exception as e:
        print("KIYAS", k, type(e).__name__, str(e)[:100])
