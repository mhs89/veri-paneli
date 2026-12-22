import sys, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx, pandas as pd
from src import tms29, oranlar as o, kap_denetimi as kd, kap_sinyalleri as ks, kap_bilanco as kb, kap_anlasma as ka
tms29.yukle()
for k in "ASELS EREGL TUPRS GEREL".split():
    df, g = o.tablo_al(k, None); c = max(df.columns)
    print("==", k, g, c)
    for i, a in enumerate(df.index):
        if any(x in o._norm(a) for x in ("finansal borç", "yükümlülük", "kiralama", "borçlanma")): print("ISY", i, a, round(float(df[c].iloc[i] or 0) / 1e6))
    b = kd.dene(lambda: ks.bildirimler(k, limit=5000) or 1 / 0)
    fr = kb.finansal_raporlar(b); print("bildirim", len(b), min(x["tarih"] for x in b), "rapor", [(x["no"], str(x["tarih"])[:10]) for x in fr])
    s = kd.dene(lambda: httpx.get(kb.URL.format(no=fr[0]["no"]), headers=ka.BASLIK, timeout=30, follow_redirects=True).text)
    r = kb.ayristir(s)
    for rol, t in r["tablolar"].items():
        if rol.startswith("21"):
            for a, v in t["satirlar"].items():
                if any(x in a.lower() for x in ("borr", "borow", "lease", "liabilit", "payable", "debt", "bond", "loan")): print("KAP", rol, a, [round((x or 0) * r["carpan"] / 1e6) for x in v[:2]])
k = "ASELS"
from borsapy._providers.kap import get_kap_provider
oid = get_kap_provider().get_member_oid(k); print("oid", oid)
for govde in ({"fromDate": "2025-10-01", "toDate": "2025-12-20", "mkkMemberOidList": [oid], "disclosureClass": "FR", "memberType": "IGS", "subjectList": []},
              {"fromDate": "2025-01-01", "toDate": "2025-12-31", "mkkMemberOidList": [oid], "disclosureClass": "FR"}):
    try:
        y = httpx.post("https://www.kap.org.tr/tr/api/disclosure/members/byCriteria", json=govde, headers=ka.BASLIK, timeout=30)
        print("API", y.status_code, y.text[:1500])
    except Exception as e: print("API", repr(e))
