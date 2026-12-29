"""Test dalı: kör bilanço havuzu, işaretlerin geçmişi ve 10 soru (tanım: config/on_kayit.yaml kor_bilanco; kod claude/kor-bilanco dalındaki src/kor_bilanco.py).
   python tani/k4.py havuz   -> veri kontrolü, getiri YAZMAZ      python tani/k4.py sonuc -> config/kor_bilanco.json"""
import gzip, json, random, sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd
from src import getiri, kor_bilanco as K
NE = sys.argv[1]; C = Path("cikti"); T = Path("tani/cikti")
AD = {"DGKLB": "DGNMO", "EFORC": "EFOR", "GUSGR": "TURSG", "IPEKE": "TRENJ", "KOZAA": "TRMET", "KOZAL": "TRALT", "ITTFH": "LRSHO", "KARYE": "A1YEN", "KERVT": "BESLR",
      "MIPAZ": "LYDHO", "PEHOL": "TEHOL", "RHEAG": "ICUGS", "TIRE": "MNDTR", "YKGYO": "KGYO", "MRDIN": "OYAKC"}
RAP = {}
for f in sorted(T.glob("r_*.json.gz")):
    for k, v in json.loads(gzip.decompress(f.read_bytes())).items():
        for r in v:
            e = RAP.setdefault(k, {}).get(str(r["no"]))
            if e is None or (e["o"] or {}).get("hata"): RAP[k][str(r["no"])] = r
from src import evren, sektor_eslesme as se
ADLAR, BUL = json.loads((T / "adlar.json").read_text()), json.loads((T / "bulten.json").read_text())
CIKAN_SEK = {"ADANA": "Taş, toprak (çimento)", "AKPAZ": "Ticaret", "ANACM": "Taş, toprak (çimento)", "ANELT": "İletişim", "ASCEL": "Metal ana", "ASLAN": "Taş, toprak (çimento)", "ATPET": "Kimya, petrol, plastik",
             "BAKAN": "İletişim", "METAL": "Gayrimenkul", "BMEKS": "Ticaret", "BOLUC": "Taş, toprak (çimento)", "BOYP": "Ticaret", "DENCM": "Taş, toprak (çimento)", "DGZTE": "Kağıt, basım", "ESEMS": "Tekstil",
             "IZOCM": "Taş, toprak (çimento)", "KIPA": "Ticaret", "NTTUR": "Turizm", "OLMK": "Kağıt, basım", "OZBAL": "Metal ana", "PIMAS": "Kimya, petrol, plastik", "ROYAL": "Tekstil", "SODA": "Kimya, petrol, plastik",
             "TRKCM": "Taş, toprak (çimento)", "UNYEC": "Taş, toprak (çimento)"}
SH = evren.sektor_haritasi(); print("sektor haritasi", len(SH))
META = {k: [a, CIKAN_SEK.get(k) or SH.get(k) or se.addan_sektor(a), "cikti" if BUL[k][1] < "2026-11-25" and k not in AD else "islemde"] for k, a in ADLAR.items()}
TUFE = getiri.aylik_tufe("2014-01-01"); IDX = (1 + TUFE).cumprod(); IDX.index = pd.PeriodIndex(IDX.index, freq="M")
print("TUFE", IDX.index[0], IDX.index[-1], len(IDX))
def ort_kat(bitis):
    p = pd.Period(bitis[:7], "M"); a, b = IDX.reindex(pd.period_range(p - 11, p, freq="M")), IDX.reindex(pd.period_range(p - 23, p - 12, freq="M"))
    return None if a.isna().any() or b.isna().any() else a.mean() / b.mean()
def son_kat(bitis): p = pd.Period(bitis[:7], "M"); return IDX.get(p) / IDX.get(p - 12)
yakin = lambda a, b, t: a is not None and b is not None and (abs(a - b) <= t * max(abs(a), abs(b)) or abs(a - b) < 1)
ANA = ("satis", "brut", "net", "cfo")
def sec(l):
    """İlk yayımlanan rapor (10 gün içinde konsolide öncelikli) + sonradan rakamı değişti mi."""
    g = sorted((r for r in l if r["o"] and not r["o"].get("hata")), key=lambda r: (r["gun"], int(r["no"])))
    if not g: return None, "okunamadi"
    ilk = date.fromisoformat(g[0]["gun"]); a = [r for r in g if (date.fromisoformat(r["gun"]) - ilk).days <= 10]
    s = next((r for r in a if r["o"]["nitelik"] == "Konsolide"), a[0]); o = s["o"]
    for r in g:
        x = r["o"]
        if r is not s and x["nitelik"] == o["nitelik"] and x["bitis"] == o["bitis"] and x.get("kum") and o.get("kum"):
            if any(not yakin(x["kum"].get(k), o["kum"].get(k), .005) for k in ANA if o["kum"].get(k) is not None) or not yakin((x.get("bil") or {}).get("ozkaynak"), (o.get("bil") or {}).get("ozkaynak"), .005): return s, "duzeltildi"
    return s, None
SEC = {k: sec(list(v.values())) for k, v in RAP.items()}
def fav(d):
    if d.get("brut") is None: return None, None
    e = d["brut"] - sum(abs(d.get(a) or 0) for a in ("pazarlama", "genel_yonetim", "arge")); return e, None if d.get("amortisman") is None else e + abs(d["amortisman"])
def komsu(kod, y, o):
    """Satış, brüt ve net kâr komşu raporla tutuyor mu: 'tutar' | 'tutmaz' | 'yok'."""
    son, once = SEC.get(f"{kod}|{y + 1}", (None,))[0], SEC.get(f"{kod}|{y - 1}", (None,))[0]
    def uy(a, b, k):   # a: sonraki raporun geçen yıl sütunu, b: kendi raporu
        return all(yakin(a.get(q), b.get(q), .02) for q in ("satis", "brut", "net")) or bool(k) and all(yakin(a.get(q), (b.get(q) or 0) * k, .02) for q in ("satis", "brut", "net"))
    if son and son["o"]["nitelik"] == o["nitelik"] and son["o"].get("kum0") and not (o["bitis"] < "2023-12-31" <= son["o"]["bitis"] and (son["o"]["kum"] or {}).get("parasal")):
        return "tutar" if uy(son["o"]["kum0"], o["kum"], son_kat(son["o"]["bitis"])) else "tutmaz"
    if once and once["o"]["nitelik"] == o["nitelik"] and once["o"].get("kum"):
        if o["kum"].get("parasal") and once["o"]["bitis"] < "2023-12-31": return "yok"      # geçiş yılı: geçen yıl sütunu baştan hesaplanmış, kıyas kurulamaz
        return "tutar" if uy(o["kum0"], once["o"]["kum"], son_kat(o["bitis"])) else "tutmaz"
    return "yok"
P = pd.concat([pd.read_parquet(f) for f in sorted(C.rglob("isy_*.parquet"))]); P = P[P["duz"] > 0].drop_duplicates(["kod", "gun"])
ISY = {k: x.set_index("gun").drop(columns="kod").sort_index() for k, x in P.groupby("kod")}; YH = pd.read_parquet(next(C.rglob("yahoo.parquet")))
E = pd.read_parquet(next(C.rglob("endeks.parquet"))); xu, xt = E["fiyat"].dropna(), E["getiri"].dropna(); b0 = xt.index[0]
BT = xt.reindex(xu.index).ffill().where(xu.index >= b0, xu / xu.asof(b0) * xt.iloc[0])
TERS = {v: k for k, v in AD.items()}
SINIR = pd.Timestamp("2020-03-13")
def sicrama(s): r = s.pct_change().dropna(); return int((r.abs() > np.where(r.index >= SINIR, .13, .24)).sum())
def fiyat(kod, g):
    for k in (kod, TERS.get(kod), AD.get(kod)):
        f = ISY.get(k)
        if f is not None and len(f.loc[g:g + pd.Timedelta(days=10)]): return k, f
    return None, None
say, H = Counter(), []
for key, (r, sorun) in sorted(SEC.items()):
    kod, y = key.split("|"); y = int(y); ad, sektor, durum = META.get(kod, [kod, None, None])
    if y > 2024: continue          # 2025 raporu yalnız 2024'ün komşu kontrolü için okundu (12 ayı dolmadı)
    if r is None: say["rapor okunamadi/tanınmadı"] += 1; continue
    o = r["o"]
    if o["bicim"] != "genel" or sektor in ("GYO", "Holding", "Yatırım ortaklığı", "Spor", "Banka", "Sigorta", "Finansal kiralama/faktoring", "Aracı kurum"): say["kapsam dışı sektör"] += 1; continue
    if sorun: say["sonradan düzeltilmiş rapor"] += 1; continue
    a, b, n = o.get("kum"), o.get("kum0"), o.get("bil")
    if o["ay"] != 12 or not a or not b or not n: say["12 aylık değil ya da geçen yıl sütunu yok"] += 1; continue
    if not (a.get("satis") or 0) > 0 or not (b.get("satis") or 0) > 0: say["satışı yok"] += 1; continue
    ana, fv = fav(a); ana0, _ = fav(b)
    if None in (ana, fv, ana0, a.get("net"), b.get("net"), a.get("cfo"), n.get("nakit"), n.get("ozkaynak")) or not n.get("kvy") or not n.get("donen"): say["satır eksik"] += 1; continue
    tms = o["bitis"] >= "2023-12-31" and bool(a.get("parasal")); kat = 1.0 if tms else ort_kat(o["bitis"])
    if not kat: say["TÜFE yok"] += 1; continue
    kx = komsu(kod, y, o); S = a["satis"] / 100
    nb = n["borc_kv"] + n["borc_uv_kv"] + n["borc_uv"] - n["nakit"] - n["fin_yatirim"]
    m = {"satis0": b["satis"] * kat / S, "brut": a["brut"] / S, "brut0": b["brut"] * kat / S, "ana": ana / S, "ana0": ana0 * kat / S, "net": a["net"] / S, "net0": b["net"] * kat / S,
         "cfo": a["cfo"] / S, "cfo0": None if b.get("cfo") is None else b["cfo"] * kat / S, "favok": fv / S, "net_borc": nb / S, "cari": n["donen"] / n["kvy"]}
    if abs(m["net"]) > 300 or m["satis0"] > 1000: say["satışı kârına göre çok küçük"] += 1; continue
    g = pd.Timestamp(r["gun"]) + pd.Timedelta(days=1); fk_, f = fiyat(kod, g)
    if f is None: say["fiyat yok (işlem görmüyor ya da kaynakta yok)"] += 1; continue
    w = f.loc[g:]; gir = w.index[0]; ex = f.loc[gir:gir + pd.Timedelta(days=365)]; cik = ex.index[-1]
    if gir not in BT.index: say["endeks günü yok"] += 1; continue
    yy = YH[k2].loc[gir:gir + pd.Timedelta(days=365)].dropna() if (k2 := next((q for q in (kod, fk_) if q in YH), None)) else pd.Series(dtype=float)
    yy = yy if len(yy) and yy.index[0] == gir and abs((yy.index[-1] - cik).days) <= 7 else None
    ra = ex["duz"].iloc[-1] / ex["duz"].iloc[0] - 1; kaynak = "tek"
    if yy is not None:
        rb = yy.asof(cik) / yy.iloc[0] - 1; kaynak = "iki"
        if abs(ra - rb) > .03 * max(1, 1 + ra):
            ja, jb = sicrama(ex["duz"]), sicrama(yy); kaynak = "iki_secildi"
            if ja and not jb: ra = rb; ex = pd.DataFrame({"duz": yy})
            elif not (jb and not ja): say["fiyat kaynakları uyuşmuyor"] += 1; continue
    elif sicrama(ex["duz"]): say["tek kaynak, fiyatta sıçrama"] += 1; continue
    ser0 = f["sermaye"].loc[:o["bitis"]]; s0, s1 = (ser0.iloc[-1] if len(ser0) else None), f["sermaye"].loc[gir]
    pdg = f["ham"].loc[gir] * s1 if s1 and s0 and abs(s1 / s0 - 1) < .001 and n.get("sermaye") and abs(n["sermaye"] / s1 - 1) < .01 else None
    e1 = f.loc[:gir - pd.Timedelta(days=365)]; gd = None
    if len(e1) and (gir - pd.Timedelta(days=365) - e1.index[-1]).days <= 10 and not sicrama(f["duz"].loc[e1.index[-1]:gir]): gd = (f["duz"].loc[gir] / e1["duz"].iloc[-1]) / (BT.loc[gir] / BT.asof(e1.index[-1])) - 1
    m |= {"pd_var": pdg is not None, "fk": pdg / a["net"] if pdg and a["net"] > 0 else None, "pddd": pdg / n["ozkaynak"] if pdg and n["ozkaynak"] > 0 else None, "gidis": gd}
    H.append({"kod": kod, "yil": y, "no": r["no"], "gun": r["gun"], "ad": ad, "sektor": sektor, "durum": durum, "komsu": kx, "tms": tms, "olcu": m, "gir": gir, "cik": cik, "fkod": fk_, "kaynak": kaynak,
              "getiri": ra, "bist": BT.asof(gir + pd.Timedelta(days=365)) / BT.loc[gir] - 1, "erken": (gir + pd.Timedelta(days=365) - cik).days > 10, "ex": ex["duz"]})
H.sort(key=lambda h: (h["gir"], h["kod"]))
for h in H:
    q = [x["olcu"] for x in H if h["gir"] - pd.Timedelta(days=365) <= x["gir"] <= h["gir"] and x is not h and x["olcu"]["pd_var"]]
    a, b = [x["fk"] for x in q if x["fk"]], [x["pddd"] for x in q if x["pddd"]]
    h["olcu"] |= {"fk_ort": float(np.median(a)) if len(a) >= 30 else None, "pddd_ort": float(np.median(b)) if len(b) >= 30 else None}
    h["isaret"] = K.isaretler(h["olcu"])
D = pd.DataFrame([{k: v for k, v in h.items() if k not in ("olcu", "ex", "isaret")} for h in H])
print("RAPOR", sum(int(k[-4:]) <= 2024 for k in SEC), "HAVUZ", len(H), "sirket", D.kod.nunique(), "\nELENEN", dict(say))
print("YIL", D.yil.value_counts().sort_index().to_dict(), "\nCIKAN sirket", D[D.durum == "cikti"].kod.nunique(), "rapor", int((D.durum == "cikti").sum()), sorted(D[D.durum == "cikti"].kod.unique()))
print("KOMSU", D.komsu.value_counts().to_dict(), "KAYNAK", D.kaynak.value_counts().to_dict(), "12 ay dolmadan biten", int(D.erken.sum()), "SEKTOR", D.sektor.value_counts(dropna=False).to_dict())
SEKB = {}
def uygun(h): return h["komsu"] == "tutar" and all(v is not None for v in h["isaret"].values()) and h["sektor"] and h["olcu"]["cfo0"] is not None and SEKB[h["yil"], h["sektor"]] >= 5
SEKB = Counter((h["yil"], h["sektor"]) for h in H); U = [h for h in H if uygun(h)]
print("SORU OLABILIR", len(U), "sirket", len({h["kod"] for h in U}), "yil", dict(sorted(Counter(h["yil"] for h in U).items())), "cikan sirket", sorted({h["kod"] for h in U if h["durum"] == "cikti"}))
print("ISARET", {k: dict(Counter(str(h["isaret"][k]) for h in H)) for k in K.NEDENLER})
rnd = random.Random(20261229); sira = sorted(U, key=lambda h: (h["kod"], h["yil"])); rnd.shuffle(sira); S = []
def ekle(l, n):
    for h in l:
        if sum(1 for x in S if x.get("_g") == n[1]) >= n[0]: break
        if h["kod"] in {x["kod"] for x in S} or sum(x["yil"] == h["yil"] for x in S) >= 2 or sum(x["sektor"] == h["sektor"] for x in S) >= 2: continue
        S.append({**h, "_g": n[1]})
ekle([h for h in sira if h["durum"] == "cikti"], (2, "c")); ekle([h for h in sira if h["durum"] != "cikti"], (10 - len(S), "k")); rnd.shuffle(S)
if NE == "havuz":
    print("SECILEN", [(h["kod"], h["yil"], h["sektor"], h["no"], h["gun"]) for h in S]); sys.exit()
def pay(l): return sum(h["getiri"] > h["bist"] for h in l) / len(l) if l else 0
kodl = sorted({h["kod"] for h in H}); G = {k: [] for k in kodl}
for h in H: G[h["kod"]].append(h)
rs = np.random.RandomState(20261229); cek = [rs.choice(len(kodl), len(kodl)) for _ in range(2000)]
B = np.array([[len(G[k]), sum(h["getiri"] > h["bist"] for h in G[k])] for k in kodl], float); taban = [B[c].sum(0) for c in cek]
gec = {"taban": {"n": len(H), "pay": round(pay(H), 4)}}
for k in K.NEDENLER:
    gec[k] = {}
    for ad, yon in (("+", 1), ("-", -1)):
        l = [h for h in H if h["isaret"][k] == yon]; X = np.array([[sum(h["isaret"][k] == yon for h in G[q]), sum(h["isaret"][k] == yon and h["getiri"] > h["bist"] for h in G[q])] for q in kodl], float)
        f = [x[1] / x[0] - t[1] / t[0] for c, t in zip(cek, taban) if (x := X[c].sum(0))[0]]; lo, hi = np.percentile(f, [2.5, 97.5])
        gec[k][ad] = {"n": len(l), "pay": round(pay(l), 4), "ayirir": bool(lo > 0 or hi < 0), "aralik": [round(lo, 4), round(hi, 4)]}
print("GECMIS", json.dumps(gec))
print("ortanca fark", round(float(np.median([h["getiri"] - h["bist"] for h in H])), 3), "yil taban", {y: round(pay([h for h in H if h["yil"] == y]), 2) for y in sorted({h["yil"] for h in H})}, "cikan taban", round(pay([h for h in H if h["durum"] == "cikti"]), 2))
yv = lambda v: v if v is None or isinstance(v, bool) else round(float(v), 4)
sor = []
for i, h in enumerate(S, 1):
    ex = h["ex"]; bt = BT.loc[h["gir"]:h["gir"] + pd.Timedelta(days=365)]; t = pd.DataFrame({"b": bt}).assign(a=ex.reindex(bt.index).ffill()); t = t.iloc[sorted({*range(0, len(t), 5), len(t) - 1})]
    sor.append({"id": f"k{i:02d}", "sektor": h["sektor"], "olcu": {k: yv(v) for k, v in h["olcu"].items()}, "isaret": h["isaret"],
                "cevap": {"kod": h["kod"], "ad": h["ad"], "yil": h["yil"], "no": str(h["no"]), "giris": f"{h['gir']:%d.%m.%Y}", "getiri": yv(h["getiri"]), "bist": yv(h["bist"]), "durum": h["durum"], "son": f"{h['cik']:%d.%m.%Y}", "erken": h["erken"],
                          "seri": [[g.date().isoformat(), round(a / ex.iloc[0] * 100, 1), round(b / bt.iloc[0] * 100, 1)] for g, b, a in t.itertuples()]}})
    ham = RAP[f"{h['kod']}|{h['yil']}"][str(h["no"])]["o"]; print("SORU", sor[-1]["id"], h["kod"], h["yil"], h["ad"], h["gun"], "komsu", h["komsu"], "tms", h["tms"], h["kaynak"], "\n  HAM", json.dumps({"kum": ham["kum"], "kum0": ham["kum0"], "bil": ham["bil"]}), "\n  OLCU", sor[-1]["olcu"], sor[-1]["isaret"], sor[-1]["cevap"]["getiri"], sor[-1]["cevap"]["bist"], "ham fiyat", float(ISY[h["fkod"]]["ham"].loc[h["gir"]]), "sermaye", float(ISY[h["fkod"]]["sermaye"].loc[h["gir"]]))
Path("tani/cikti/kor_bilanco.json").write_text(json.dumps({"surum": 1, "tarih": "2026-12-29", "havuz": {"rapor": len(H), "sirket": int(D.kod.nunique()), "yil0": int(D.yil.min()), "yil1": int(D.yil.max()), "cikan": int(D[D.durum == "cikti"].kod.nunique()), "soru": len(U)}, "gecmis": gec, "sorular": sor}, ensure_ascii=False, indent=1))
