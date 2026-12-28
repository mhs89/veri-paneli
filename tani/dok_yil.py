"""Test dalı: önceki yıl sonu raporlarının tabloları (son rapordaki bil0 tarihine göre) ve ilk koşuda okunamayan son raporlar."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx
from src import kap_bilanco as kb, kap_denetimi as kd, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
d = kd.depo_oku(); rapor, liste = d["rapor"], d["liste"]
son = {}
for f in Path("tani/cikti").glob("parca_*.json.gz"):
    son |= json.loads(gzip.decompress(f.read_bytes()))
isler = []
for k, r in sorted(rapor.items()):
    if "hata" in son.get(k, {"hata": 1}) and r.get("no"):
        isler.append((k, "son", [r["no"]], None))
    s = r.get("son")
    if s and s.get("bil0_tarih") and s["bicim"] == "genel":
        y = int(r["donem"][0]) - 1
        nolar = [no for no, v in sorted(liste.get(k, {}).items(), key=lambda x: -int(x[0])) if [v[0], v[1]] == [y, 4]]
        if nolar:
            isler.append((k, "yil", nolar[:3], s["nitelik"]))
isler = isler[i::n]
def cek(no):
    def al():
        y = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=60, follow_redirects=True); y.raise_for_status(); return y.text
    return kb.ayristir(kd.dene(al))
def bir(x):
    kod, tur, nolar, nit = x
    try:
        for no in nolar:
            r = cek(no)
            if nit is None or r["nitelik"] == nit:
                t = {rol: {"sutunlar": [[str(a) if a else None, str(b)] for a, b in v["sutunlar"]], "satirlar": v["satirlar"]} for rol, v in r["tablolar"].items() if not rol.startswith("6")}
                return f"{kod}|{tur}", {"no": no, "bicim": r["bicim"], "nitelik": r["nitelik"], "carpan": r["carpan"], "para": r["para"], "tablolar": t}
        return f"{kod}|{tur}", {"hata": "nitelik uymuyor"}
    except Exception as e:
        return f"{kod}|{tur}", {"hata": f"{type(e).__name__}: {e}"[:200]}
t0 = time.time()
with ThreadPoolExecutor(2) as h:
    out = dict(h.map(bir, isler))
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/yil_{i}.json.gz").write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode()))
print("sayfa", len(out), "hata", sum("hata" in v for v in out.values()), "sn", round(time.time() - t0))
