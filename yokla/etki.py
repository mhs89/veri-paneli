"""Adil aralık aynı fiyat ve oranlarla iki kez: İş Yatırım ortalamasıyla (eski) ve kendi 5 yıllık ortalamamızla (yeni). Yalnız test dalı."""
import collections, sys, threading, types, json
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, ".")
import pandas as pd
import streamlit_app as app
from src import adil_aralik as aa, carpan_gecmisi as cg, evren as evm, metrikler, oranlar as orn, temel_skor
ham = evm.evren_verisi(tanilama=False)
alt = aa.alt_sektor_haritasi()
ham["sektor"] = ham["sektor"].fillna(ham.index.to_series().map(evm.sektor_haritasi()))
ham["sektor"] = ham.index.to_series().map(alt).fillna(ham["sektor"])
yeni, eski = ham, ham.copy()
for s in cg.SUTUN.values():
    eski[s] = ham[s + "_isy"]; eski[s + "_bas"] = eski[s + "_son"] = None
print("evren", len(ham), "oran_kaynak", ham["oran_kaynak"].value_counts().to_dict(), {s: (int(eski[s].notna().sum()), int(yeni[s].notna().sum())) for s in cg.SUTUN.values()})
likit = ham.index[pd.to_numeric(ham["hacim_3a_mn_usd"], errors="coerce") >= aa.LIKIT_MIN_MN_USD]
asil, kayit = aa.hesapla, threading.local()
def yakala(*x, **y):
    kayit.x = (x, y); return asil(*x, **y)
aa.hesapla = yakala
def bir(k):
    rr = types.SimpleNamespace(bilanco={}, banka=k in metrikler.BANKALAR, metrik={})
    try:
        s, f = app.adil_aralik_hesabi(k, rr, yeni)
        x, y = kayit.x
        return k, asil(x[0], eski, *x[2:], **y), s, f
    except Exception as e:
        return k, None, None, f"{type(e).__name__} {e}"[:60]
with ThreadPoolExecutor(8) as h:
    R = list(h.map(bir, likit))
print("likit", len(likit), "hata", [(k, f) for k, s, _, f in R if s is None][:10])
R = [r for r in R if r[1] is not None]
d = lambda s: "aralik" if s["alt"] is not None else (s.get("durum") or "yok")
print("DURUM eski", dict(collections.Counter(d(a) for _, a, _, _ in R)), "yeni", dict(collections.Counter(d(b) for _, _, b, _ in R)))
print("BELIRSIZLIK eski", dict(collections.Counter(a["belirsizlik"] for _, a, _, _ in R if a["alt"])), "yeni", dict(collections.Counter(b["belirsizlik"] for _, _, b, _ in R if b["alt"])))
b100 = set(ham.index[ham["bist100"]])
print("BIST100", len(b100 & {r[0] for r in R}), "eski", sum(r[1]["alt"] is not None for r in R if r[0] in b100), "yeni", sum(r[2]["alt"] is not None for r in R if r[0] in b100))
print("GIDEN", sorted((k, d(b), len(b["modeller"])) for k, a, b, _ in R if a["alt"] and not b["alt"]))
print("GELEN", sorted((k, d(a), round(b["orta"], 2), round(f, 2)) for k, a, b, f in R if b["alt"] and not a["alt"]))
ik = pd.DataFrame([dict(kod=k, fiyat=f, eski=a["orta"], yeni=b["orta"], eski_a=a["alt"], eski_u=a["ust"], yeni_a=b["alt"], yeni_u=b["ust"], b100=k in b100) for k, a, b, f in R if a["alt"] and b["alt"]]).set_index("kod")
ik["deg"] = ik.yeni / ik.eski - 1
print("IKISINDE", len(ik), ">%10", int((ik.deg.abs() > .1).sum()), ">%20", int((ik.deg.abs() > .2).sum()), "medyan", round(ik.deg.median(), 3), "yon degisen", sorted(ik.index[(ik.eski > ik.fiyat) != (ik.yeni > ik.fiyat)]))
print(ik.reindex(ik.deg.abs().sort_values(ascending=False).index).head(25).round(2).to_string())
def yer(f, a, u): return "alt" if f < a else "ust" if f > u else "ic"
y = {k: (yer(r.fiyat, r.eski_a, r.eski_u), yer(r.fiyat, r.yeni_a, r.yeni_u)) for k, r in ik.iterrows()}
print("ARALIGA GORE YER", dict(collections.Counter(y.values())), {k: v for k, v in y.items() if v[0] != v[1]})
print("UCTA+ARALIK", sorted((k, [(x["oran"], round(x["orta"], 1)) for x in aa.sayilmayanlar(b)], round(f, 2), k in b100) for k, _, b, f in R if aa.sayilmayanlar(b)))
print("eski ucta+aralik", sum(bool(aa.sayilmayanlar(a)) for _, a, _, _ in R))
for k in ("THYAO", "PGSUS", "SISE", "TUPRS"):
    r = next((r for r in R if r[0] == k), None)
    if r: print(k, r[3], [(n, d(s), s["alt"], s["ust"], [(m["model"], round(m["fiyatlar"][1], 1), m["kaynak"]) for m in s["modeller"]]) for n, s in (("eski", r[1]), ("yeni", r[2]))])
print("KENDI GECMISI YAZISI: eski var yeni yok (likit)", {s: [k for k in likit if eski[s].get(k) and pd.notna(eski[s].get(k)) and pd.isna(yeni[s].get(k)) and sum(ham["sektor"] == ham["sektor"].get(k)) < 5] for s in cg.SUTUN.values()})
x = pd.Series({k: pd.to_numeric(ham.at[k, "fk"], errors="coerce") for k in likit})
o = cg.oku(); g = pd.Series({k: v[-1] for k, v in o["fk"].items()}); g = (g / x.reindex(g.index) - 1).dropna()
print("SON HAFTA/CANLI F/K", len(g), "medyan", round(g.median(), 3), "±%5 dışı", g[g.abs() > .05].round(2).to_dict())
y = cg.ekle(o, orn.oku(), cg.fiyat_gunu()); print("EKLE", y["haftalar"][-1], {a: sum(v[-1] is not None for v in y[a].values()) for a in cg.SINIR}, "THYAO", y["fk"]["THYAO"][-3:], y["fd"]["THYAO"][-3:])
