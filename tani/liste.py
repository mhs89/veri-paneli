"""Test dalı: son 14 ayda yatırım/tesis/kapasite konulu KAP bildirimleri ve metinleri."""
import gzip, json, re, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from src import kap_akisi as kk, kap_anlasma as ka
i, n = int(sys.argv[1]), int(sys.argv[2])
# her parça kendi tarih dilimini tarar ve metnini okur
bugun, GUN = date.today(), 426
dilim = GUN // n
bit = bugun - timedelta(days=dilim * i); bas = bit - timedelta(days=dilim - 1)
ANAHTAR = re.compile(r"yatırım|tesis|fabrika|kapasite|devreye|santral|teşvik|üretim|hat kurul|inşaat|arazi|proje", re.I)
HARIC = re.compile(r"yatırım fonu|yatırım kuruluşu|yatırımcı ilişk|yatırımcı takvim|gayrimenkul yatırım fon|genel kurul|ihraç|varant|pay dışında|portföy", re.I)
ham = []
a = bas
while a <= bit:
    b = min(a + timedelta(days=9), bit)
    ham += kk._sor(a, b, "ODA", 5); a = b + timedelta(days=1); time.sleep(1)
konu = Counter()
sec = {}
for x in ham:
    if not str(x.get("stockCodes") or "").strip():
        continue
    k, o = str(x.get("subject") or ""), str(x.get("summary") or "")
    konu[k] += 1
    m = f"{k} {o}"
    if ANAHTAR.search(m) and not HARIC.search(m):
        sec[x["disclosureIndex"]] = {"kod": x["stockCodes"], "tarih": x["publishDate"], "konu": k, "ozet": o}
def bir(no):
    try:
        return no, ka.bildirim_metni(ka._getir(str(no)))
    except Exception as e:
        return no, "HATA " + str(e)[:100]
with ThreadPoolExecutor(2) as h:
    for no, m in h.map(bir, sorted(sec, reverse=True)[:330]):
        sec[no]["metin"] = m[:6000]
Path("cikti").mkdir(exist_ok=True)
Path(f"cikti/liste_{i}.json.gz").write_bytes(gzip.compress(json.dumps({"konu": konu, "sec": sec, "bas": str(bas), "bit": str(bit), "ham": len(ham)}, ensure_ascii=False).encode()))
print(bas, bit, len(ham), len(sec), sum(str(v.get("metin", "HATA")).startswith("HATA") for v in sec.values()))
