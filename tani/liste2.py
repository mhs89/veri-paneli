"""Test dalı: ilk koşuda KAP'ın kestiği bildirimler ve eksik tarih dilimi, yavaş."""
import gzip, json, re, sys, time
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi as kk, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
src = open("tani/liste.py").read()
ANAHTAR = re.compile(re.search(r'ANAHTAR = re.compile\(r"(.*)", re.I\)', src)[1], re.I); HARIC = re.compile(re.search(r'HARIC = re.compile\(r"(.*)", re.I\)', src)[1], re.I)
sec = {}
for f in Path("tani/cikti").glob("liste_*.json.gz"):
    sec |= json.loads(gzip.decompress(f.read_bytes()))["sec"]
is_ = {k: v for k, v in sec.items() if not v.get("metin") or v["metin"].startswith("HATA")}
if not Path("tani/cikti/liste_4.json.gz").exists() and i == 0:
    a, bit = date(2026, 6, 2), date(2026, 7, 13)
    ek = {}
    while a <= bit:
        b = min(a + timedelta(days=9), bit)
        for x in kk._sor(a, b, "ODA", 5):
            k, o = str(x.get("subject") or ""), str(x.get("summary") or "")
            if str(x.get("stockCodes") or "").strip() and ANAHTAR.search(f"{k} {o}") and not HARIC.search(f"{k} {o}"):
                ek[str(x["disclosureIndex"])] = {"kod": x["stockCodes"], "tarih": x["publishDate"], "konu": k, "ozet": o}
        a = b + timedelta(days=1); time.sleep(1.5)
    nolar = sorted(ek)
    is_ = ek
else:
    n_ = n - 1
    nolar = sorted(is_)[(i - 1)::n_] if i else []
out, hata, t0 = {}, 0, time.time()
for no in nolar:
    if time.time() - t0 > 1200: break
    try:
        out[no] = is_[no] | {"metin": ka.bildirim_metni(ka._getir(no))[:6000]}
    except Exception as e:
        out[no] = is_[no] | {"metin": "HATA " + str(e)[:80]}; hata += 1; time.sleep(4)
    time.sleep(0.8)
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/liste_ek{i}.json.gz").write_bytes(gzip.compress(json.dumps({"sec": out, "konu": {}, "bas": "", "bit": "", "ham": 0}, ensure_ascii=False).encode()))
print(len(nolar), len(out), "hata", hata, round(time.time() - t0))
