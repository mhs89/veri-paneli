"""Test dalı: bütün hisselerin son KAP finansal raporundaki tablolar (ham satırlar) + örnek sayfalar."""
import gzip, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx
from src import kap_bilanco as kb, kap_denetimi as kd, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
ORNEK = {"NETAS", "THYAO", "ASTOR", "KCHOL", "EKGYO", "AKBNK", "TUPRS", "KONTR", "SASA", "ULKER"}
rapor = kd.depo_oku()["rapor"]
isler = [(k, r["no"]) for k, r in sorted(rapor.items()) if r.get("no")][i::n]
Path("cikti/ham").mkdir(parents=True, exist_ok=True)
def bir(x):
    kod, no = x
    def al():
        y = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=60, follow_redirects=True); y.raise_for_status(); return y.text
    try:
        s = kd.dene(al)
    except Exception as e:
        return kod, {"no": no, "hata": f"{type(e).__name__}: {e}"[:200]}
    if kod in ORNEK:
        Path(f"cikti/ham/{kod}.html.gz").write_bytes(gzip.compress(s.encode()))
    r = kb.ayristir(s)
    t = {rol: {"sutunlar": [[str(a) if a else None, str(b)] for a, b in v["sutunlar"]], "satirlar": v["satirlar"]}
         for rol, v in r["tablolar"].items() if not rol.startswith("6")}
    ek = sorted(set(re.findall(r'(?:file/download/|/BildirimPdf/)[0-9a-zA-Z]+', s.replace("\\/", "/"))))
    return kod, {"no": no, "uzunluk": len(s), "bicim": r["bicim"], "nitelik": r["nitelik"], "carpan": r["carpan"], "para": r["para"], "tablolar": t, "ek": ek[:10]}
t0 = time.time()
with ThreadPoolExecutor(2) as h:
    out = dict(h.map(bir, isler))
Path(f"cikti/parca_{i}.json.gz").write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode()))
print("sayfa", len(out), "hata", sum("hata" in v for v in out.values()), "sn", round(time.time() - t0))
