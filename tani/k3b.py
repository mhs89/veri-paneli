"""Test dalı: yıl sonu raporları (ilk yayımlanan, konsolide öncelikli) + aynı dönemin sonraki raporları. Getiri yok."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src import kap_bilanco as kb, kap_denetimi as kd
i, n = int(sys.argv[1]), int(sys.argv[2])
isler = json.loads(gzip.decompress(Path("tani/cikti/isler.json.gz").read_bytes()))
VAR = {str(r["no"]) for f in Path("tani/cikti").glob("r_*.json.gz") for v in json.loads(gzip.decompress(f.read_bytes())).values() for r in v if not (r["o"] or {}).get("hata")}
isler = [x for x in ([k, y, [a for a in l[:5] if str(a[1]) not in VAR]] for k, y, l in isler) if x[2]][i::n]      # yalnız okunamamış sayfalar
ust = [0]
def oku(no):
    if ust[0] >= 8: return {"hata": "atlandi"}      # KAP bu adresi kesti: kalan ikinci turda
    try: o = kd.dene(lambda: kb.indir(str(no)), kez=3, bekle=4); ust[0] = 0
    except Exception as e: ust[0] += 1; return {"hata": type(e).__name__}
    time.sleep(0.6)
    if o is None: return None
    o = {k: v for k, v in kd._duzelt(o).items() if k not in ("ceyrek", "ceyrek0", "ek")}
    return o
def bir(x):
    # x: [kod, yil, [[gun, no], ...]] eskiden yeniye
    kod, yil, l = x
    return f"{kod}|{yil}", [{"gun": g, "no": no, "o": oku(no)} for g, no in l[:5]]
t = time.time()
with ThreadPoolExecutor(2) as h: d = dict(h.map(bir, isler))
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/r_{sys.argv[3]}{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
s = [r["o"] for v in d.values() for r in v]
print(len(d), "sayfa", len(s), "taninmayan", sum(o is None for o in s), "hata", sum(bool(o and o.get("hata")) for o in s), round(time.time() - t))
# 11:46
