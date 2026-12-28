"""Test dalı: 'Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim' formlarının metni; iş 0-1 önce eksik haftaları yeniden sorar."""
import gzip, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src import kap_anlasma as ka
KONU = "Sermaye Artırımı - Azaltımı İşlemlerine İlişkin Bildirim"
i, n = int(sys.argv[1]), int(sys.argv[2])
L = {}
for f in Path("tani/cikti").glob("b_*.json.gz"):
    for x in json.loads(gzip.decompress(f.read_bytes()))["l"]: L[x[0]] = x
VAR = {}
for f in Path("tani/cikti").glob("f_*.json.gz"):
    VAR |= {k: 1 for k, v in json.loads(gzip.decompress(f.read_bytes())).items() if v}
nolar = sorted((no for no, x in L.items() if x[3] == KONU and no not in VAR), key=int)[i::n]
def metin(h):
    d = ka._temizle(h)
    i = d.find("Yapılan Açıklama Güncelleme mi")
    if i < 0: return None
    son = d.find('"sendData"', i)
    return d[max(0, i - 200): son if 0 < son - i < 20000 else i + 9000]
ust = [0]      # üst üste başarısız: KAP bir adresten ~200 sayfadan sonra kesiyor, gerisi boş kalır
def bir(no):
    import httpx
    for a in range(3 if ust[0] < 6 else 0):
        try:
            r = httpx.get(ka.KAP_URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True); r.raise_for_status()
            m = metin(r.text)
            if m: ust[0] = 0; return no, m
        except Exception: pass
        time.sleep(1.5 * (a + 1))
    ust[0] += 1
    return no, None
t = time.time()
with ThreadPoolExecutor(2) as h: d = dict(h.map(bir, nolar))
Path("cikti2").mkdir(exist_ok=True)
Path(f"cikti2/f_{sys.argv[3]}{i}.json.gz").write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode()))
print(len(d), "bos", sum(not v for v in d.values()), round(time.time() - t))
