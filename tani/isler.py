import gzip, json, sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, ".")
from src import sektor_eslesme as se
T = Path("tani/cikti"); b = json.loads((T / "bulten.json").read_text())
L = []
for f in sorted(T.glob("liste_20*.json.gz")): L += json.loads(gzip.decompress(f.read_bytes()))
ad, d, kodsuz = {}, defaultdict(list), Counter()
for no, z, kodlar, yil, per, unvan, rt in L:
    if rt != "Yıllık" or not yil or not 2016 <= int(yil) <= 2025: continue
    ks = [k for k in str(kodlar or "").replace(" ", "").split(",") if k in b]
    if not ks: kodsuz[unvan] += 1; continue
    k = ks[0]; g = z[:10].split("."); ad[k] = (unvan, z[6:10]) if k not in ad or z[6:10] >= ad[k][1] else ad[k]
    d[k, int(yil)].append(("-".join(g[::-1]), no))
kr = json.loads(gzip.decompress(Path("config/kap_rapor_ilk.json.gz").read_bytes()))["rapor"]
fin = {k for k, v in kr.items() if (v.get("son") or {}).get("bicim") not in (None, "genel")}
DIS = {"GYO", "Yatırım ortaklığı", "Banka", "Sigorta", "Finansal kiralama/faktoring", "Aracı kurum", "Holding", "Spor"}
sek = {k: se.addan_sektor(v[0]) for k, v in ad.items()}; elle = se.elle_esleme()
at = {k for k in ad if k in fin or elle.get(k, sek[k]) in DIS}
isler = [[k, y, sorted(l)] for (k, y), l in sorted(d.items()) if k not in at]
(T / "isler.json.gz").write_bytes(gzip.compress(json.dumps(isler).encode())); (T / "adlar.json").write_text(json.dumps({k: v[0] for k, v in ad.items()}, ensure_ascii=False))
print("kod", len(ad), "atilan", len(at), "is", len(isler), "sayfa", sum(min(5, len(x[2])) for x in isler), Counter(x[1] for x in isler))
cik = {k for k, v in b.items() if v[1] < "2026-11-25"}
print("cikan raporu olan", len(cik & set(ad)), "yok", sorted(cik - set(ad)))
print("cikan islenecek", sorted({x[0] for x in isler} & cik)); print("kodsuz ornek", len(kodsuz), [u for u, _ in kodsuz.most_common(400) if any(w in u for w in ("AKPAZ", "TRANSTÜRK", "MENSA", "ROYAL", "BİMEKS", "KOZA", "ANSA"))][:20])
