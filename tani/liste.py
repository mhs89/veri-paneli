import sys, time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
from src import kap_anlasma as ka
H = {**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"}
def sor(a, b, **k):
    r = httpx.post("https://www.kap.org.tr/tr/api/disclosure/members/byCriteria", json={"fromDate": a, "toDate": b, "mkkMemberOidList": [], "disclosureClass": "FR", "subjectList": [], **k}, headers=H, timeout=60)
    try: j = r.json()
    except Exception: return r.status_code, r.text[:300]
    return r.status_code, j
for a, b in (("2026-11-09", "2026-11-09"), ("2026-11-03", "2026-11-05"), ("2026-10-20", "2026-11-12"), ("2025-10-20", "2025-11-12"), ("2025-11-08", "2025-11-12"), ("2025-03-03", "2025-03-12")):
    s, j = sor(a, b)
    if not isinstance(j, list): print("LISTE", a, b, s, str(j)[:300]); continue
    f = [x for x in j if x.get("subject") == "Finansal Rapor"]
    print("LISTE", a, b, s, len(j), "finansal", len(f), Counter(x.get("subject") for x in j).most_common(6), Counter(x.get("memberType", "?") for x in j).most_common(3))
    if f: print("  ornek", {k: f[0][k] for k in ("stockCodes", "relatedStocks", "year", "ruleType", "period", "disclosureIndex", "publishDate", "summary", "modifyStatus")}, "kodsuz", sum(not x.get("stockCodes") for x in f), [x["stockCodes"] for x in f if x.get("stockCodes") and "," in x["stockCodes"]][:5])
    time.sleep(1)
