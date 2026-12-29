"""Test dalı: yıl sonu finansal raporlarının ham KAP listesi (kodu boş olanlar dahil), örnek sayfa okuma, borsadan çıkanlar."""
import gzip, json, sys, time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import httpx
from src import kap_anlasma as ka, kap_bilanco as kb, kap_denetimi as kd
C = Path("tani/cikti"); C.mkdir(parents=True, exist_ok=True)
YIL = [int(sys.argv[2])] if len(sys.argv) > 2 else []
def liste():
    out = []
    def sor(a, b):
        def al():
            r = httpx.post(kd.LISTE_URL, timeout=60, headers={**ka.BASLIK, "Content-Type": "application/json", "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"},
                           json={"fromDate": a.isoformat(), "toDate": b.isoformat(), "mkkMemberOidList": [], "disclosureClass": "FR", "subjectList": []})
            r.raise_for_status(); j = r.json()
            if not isinstance(j, list): raise ValueError(str(j)[:80])
            return j
        time.sleep(1); j = kd.dene(al, kez=7, bekle=6)
        if len(j) >= 2000 and b > a:
            o = a + (b - a) // 2; return sor(a, o) + sor(o + timedelta(days=1), b)
        return j
    for y in YIL:
        a = date(y, 1, 10); son = date(y, 9, 30); n = 0
        while a <= son:
            b = min(a + timedelta(days=11), son)
            try:
                for x in sor(a, b):
                    if str(x.get("subject") or "").strip().lower() != kb.BASLIK: continue
                    if n == 0: print(y, json.dumps(x, ensure_ascii=False)[:900], flush=True)
                    n += 1
                    out.append([x.get("disclosureIndex"), x.get("publishDate"), x.get("stockCodes"), x.get("year"), x.get("period"),
                                x.get("kapTitle") or x.get("companyTitle") or x.get("title"), x.get("ruleType")])
            except Exception as e: print("HATA", a, str(e)[:100], flush=True)
            a = b + timedelta(days=1)
        print(y, n, "kodsuz", sum(1 for o in out if not o[2] and str(o[1])[6:10] == str(y)), flush=True)
    (C / f"liste_{YIL[0]}.json.gz").write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode()))
    return out
def cikan():
    from src import evren_gecmisi as eg
    g = eg._varsayilan_getir(); ilk = {}; son = {}; kap = {}
    a = date(2015, 12, 1)
    while a <= date(2026, 12, 28):       # haftada bir gün yeter: kimler ne zaman işlem görmüş
        for d in range(5):
            t = a + timedelta(days=d)
            try: df = eg.bulten_indir(t, g)
            except Exception as e: df = None
            if df is not None and len(df):
                for k, f in zip(df.kod, df.kapanis): ilk.setdefault(k, t.isoformat()); son[k] = t.isoformat(); kap[k] = f
                break
        a += timedelta(days=7)
    d = {k: [ilk[k], son[k], kap[k]] for k in ilk}
    (C / "bulten.json").write_text(json.dumps(d)); mx = max(son.values())
    c = {k: v for k, v in d.items() if v[1] < "2026-11-25"}
    print("kod", len(d), "son gun", mx, "cikan", len(c)); print(c)
def ornek(out):
    import random
    random.seed(1); s = Counter()
    for y in YIL:
        a = [o for o in out if o[2] and str(o[1])[6:10] == str(y) and str(o[4]) in ("4", "Yıllık")]
        for o in random.sample(a, min(8, len(a))):
            try: r = kd.dene(lambda: kb.indir(str(o[0])))
            except Exception as e: r = None; print(o, str(e)[:80])
            s[(y, "okundu" if r else "yok")] += 1
            if r and s[(y, "okundu")] == 1: print(y, o, json.dumps({k: r[k] for k in ("bicim", "bitis", "ay", "kum", "bil")})[:700], flush=True)
            time.sleep(1)
    print(sorted(s.items()))
if sys.argv[1] == "liste": ornek(liste())
else: cikan()
