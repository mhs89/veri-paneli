"""Tek seferlik: KAP fon bildirimi sorgu API'sinin gövdesi ve yanıtı."""
import json

import httpx

U = "https://www.kap.org.tr/tr/api/disclosure/funds/byCriteria"
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "Accept": "application/json",
     "Origin": "https://www.kap.org.tr", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"}
for g in [{"fromDate": "2026-12-01", "toDate": "2026-12-03", "fundOidList": []},
          {"fromDate": "2026-12-01", "toDate": "2026-12-03", "mkkMemberOidList": []},
          {"fromDate": "2026-12-01", "toDate": "2026-12-03"}]:
    try:
        r = httpx.post(U, json=g, headers=H, timeout=60)
        print("==", list(g), r.status_code, len(r.content))
        d = r.json()
        if isinstance(d, list):
            print("   adet", len(d), "alanlar", list(d[0])[:30] if d else None)
            pdr = [x for x in d if "Portföy Dağılım" in json.dumps(x, ensure_ascii=False)]
            print("   PDR", len(pdr), json.dumps(pdr[:2], ensure_ascii=False)[:900])
        else:
            print("   ", str(d)[:500])
    except Exception as e:
        print("==", list(g), type(e).__name__, e)
