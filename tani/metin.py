"""Test dalı: listedeki bildirimlerin tam metni (hücreler | ile ayrık) ve PDF ekinin metni. parça i/n; KAP bir IP'ye ~100 sayfa verir."""
import gzip, io, json, re, sys, time
from pathlib import Path
import httpx
from src import kap_anlasma as ka, doviz_borcu as db
i, n, ad = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
is_ = json.loads(Path(f"tani/is_{ad}.json").read_text())[i::n]     # [[no, pdf_istenir_mi], ...]
c = httpx.Client(headers=ka.BASLIK, timeout=25, follow_redirects=True)
out, hata = {}, []
def pdf(u):
    from pypdf import PdfReader
    b = c.get(u if u.startswith("http") else "https://www.kap.org.tr" + u).content
    k = b.find(b"%PDF", 0, 4096)
    if k < 0: return None
    s = PdfReader(io.BytesIO(b[k:])).pages
    return [(p.extract_text() or "")[:6000] for p in list(s)[:60]]
bas = time.time()
for no, iste in is_:
    if time.time() - bas > 1500: hata.append([no, "sure"]); continue
    try:
        h = ka._getir(no, c, deneme=5)
        t = h.replace("\\u003c", "<").replace("\\u003e", ">")
        t = re.sub(r"</t[dh]>", " | ", t); t = re.sub(r"</(?:tr|p|li)>|<br ?/?>", " ¶ ", t)
        d = ka._temizle(t); k = d.find("oda_"); m = d[k:] if k >= 0 else ""
        s = re.search(r'\s[0-9a-f]{1,3}:\["\$"', m); m = m[: s.start() if s else 30000][:30000]
        ek = db.pdf_ekleri(h); p = {}
        if iste:
            for u in ek[:2]:
                try: p[u] = pdf(u)
                except Exception as e: p[u] = str(e)[:80]
                time.sleep(.5)
        out[no] = {"m": m, "ek": ek, "pdf": p}
    except Exception as e:
        hata.append([no, f"{type(e).__name__}: {e}"[:80]])
    time.sleep(.8)
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/{ad}_{i}.json.gz").write_bytes(gzip.compress(json.dumps({"m": out, "hata": hata}, ensure_ascii=False).encode()))
print(len(out), "hata", len(hata), hata[:3])
