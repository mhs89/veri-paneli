"""KAP geri alım bildirimleri: liste biçimi ve birkaç bildirimin metni (herkese açık KAP verisi)."""
import collections, json, sys, time, os
from datetime import date, timedelta
sys.path.insert(0, os.getcwd())
import httpx
from src import kap_denetimi as kd, kap_anlasma as ka
def sor(a, b, sinif="ODA", konu=()):
    time.sleep(1)
    r = httpx.post(kd.LISTE_URL, timeout=60, headers={**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
        json={"fromDate": a.isoformat(), "toDate": b.isoformat(), "mkkMemberOidList": [], "disclosureClass": sinif, "subjectList": list(konu)})
    r.raise_for_status(); j = r.json(); assert isinstance(j, list), str(j)[:200]
    if len(j) >= 2000 and b > a:
        o = a + (b - a) // 2
        return sor(a, o, sinif, konu) + sor(o + timedelta(days=1), b, sinif, konu)
    return j
bug = date(2026, 12, 23); hep = []
for i in range(6):
    b = bug - timedelta(days=i * 4); a = b - timedelta(days=3)
    j = kd.dene(lambda: sor(a, b), 5, 5); hep += j; print(a, b, len(j), flush=True)
ga = [x for x in hep if "geri al" in ka._kucuk(str(x.get("subject"))) or "geri al" in ka._kucuk(str(x.get("summary")))]
print("KEYS", json.dumps(hep[0], ensure_ascii=False)[:900])
print("KONU", collections.Counter(x.get("subject") for x in ga).most_common(12), len(ga))
print("KODLAR", collections.Counter(str(x.get("stockCodes")) for x in ga).most_common(120))
for x in ga:
    if any(k in str(x.get("stockCodes")).split(", ") for k in ("ISCTR", "GARAN", "TBORG", "AKBNK", "SKBNK", "TSKB", "VAKBN", "HALKB", "ALBRK", "YKBNK", "QNBTR", "ISMEN")):
        print("BANKA", x.get("stockCodes"), x.get("publishDate"), x.get("disclosureIndex"), x.get("subject"), "|", str(x.get("summary"))[:150])
sec, gor = [], set()
for x in ga:
    k = str(x.get("stockCodes"))
    if ("ISCTR" in k or "GARAN" in k or len(gor) < 5) and k not in gor: gor.add(k); sec.append(x)
for x in [y for y in ga if "ISCTR" in str(y.get("stockCodes"))][:6]: 
    if x not in sec: sec.append(x)
for x in sec:
    print("\n=====", x.get("stockCodes"), x.get("disclosureIndex"), x.get("publishDate"), x.get("subject"))
    try: print(ka.bildirim_metni(ka._getir(str(x["disclosureIndex"])))[:6500])
    except Exception as e: print("HATA", type(e).__name__, e)
    time.sleep(1)
