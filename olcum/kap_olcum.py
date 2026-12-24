import sys, time, json, collections
from datetime import datetime, timedelta, date
sys.path.insert(0, ".")
import httpx
from src import kap_akisi as k
from src.kap_denetimi import LISTE_URL, dene
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"}
bugun = (datetime.utcnow() + timedelta(hours=3)).date()
def sor(a, b, s):
    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers=H, json={"fromDate": a.isoformat(), "toDate": b.isoformat(), "mkkMemberOidList": [], "disclosureClass": s, "subjectList": []})
        r.raise_for_status(); j = r.json()
        if not isinstance(j, list): raise ValueError(str(j)[:200])
        return j, len(r.content)
    t = time.time(); j, n = dene(al, kez=3); return j, round(time.time() - t, 1), n
def no(u): return u.rsplit("/", 1)[1]
t = time.time(); g = k._genel(); print("genel sayfa:", len(g), "kodlu", sum(bool(x["kod"]) for x in g), round(time.time()-t, 1), "sn", [x["tarih_saat"] for x in g][:1], [x["tarih_saat"] for x in g][-1:])
t = time.time(); eski = k.son(3); print("BUGUN EKRAN son(3):", len(eski), "hisse", len({x["kod"] for x in eski}), round(time.time()-t), "sn")
gn = {no(x["url"]) for x in g if x["kod"]}
hepsi = {}
for s in ("", "ODA", "FR", "DG", "DUY", "CA"):
    for a in (0, 1, 3, 7):
        if s != "" and a not in (3,): continue
        try:
            j, sn, b = sor(bugun - timedelta(days=a), bugun, s)
            kod = [x for x in j if str(x.get("stockCodes") or "").strip()]
            print(f"sinif={s!r} gun={a}: {len(j)} satir, kodlu {len(kod)}, {sn} sn, {b//1024} KB", collections.Counter(x.get("disclosureClass") for x in j))
            hepsi[(s, a)] = j
        except Exception as e: print(s, a, type(e).__name__, str(e)[:200])
        time.sleep(1.5)
t3 = hepsi.get(("", 3)) or sum((hepsi.get((s, 3), []) for s in ("ODA", "FR", "DG", "DUY")), [])
if t3:
    print("anahtarlar", sorted(t3[0])); print(json.dumps(next(x for x in t3 if x.get("stockCodes")), ensure_ascii=False)[:900])
    kn = {str(x["disclosureIndex"]): x for x in t3 if str(x.get("stockCodes") or "").strip()}
    gunler = collections.Counter(x["publishDate"][:10] for x in kn.values()); print("sorgu gun gun", dict(gunler))
    print("genel gun gun", dict(collections.Counter(x["tarih_saat"][:10] for x in g if x["kod"])))
    print("genelde olup sorguda olmayan", len(gn - set(kn)), [(x["kod"], x["baslik"], x["tarih_saat"]) for x in g if no(x["url"]) in gn - set(kn)][:5])
    en = {no(x["url"]) for x in eski}; print("ekranda", len(en), "sorguda", len(kn), "ekranda eksik", len(set(kn) - en), "eksik hisse", len({x["stockCodes"] for n, x in kn.items() if n not in en}), "ekranda fazla", len(en - set(kn)))
    print("eksik yeni is iliskisi", sum("yeni iş" in x["subject"].lower().replace("i̇","i") for n, x in kn.items() if n not in en))
    print("cok kodlu", [x["stockCodes"] for x in kn.values() if "," in x["stockCodes"]][:5])
    print("ozet dolu", sum(bool(x.get("summary")) for x in kn.values()), "konular", collections.Counter(x["subject"] for x in kn.values()).most_common(12))
    print("kodsuz ornek", collections.Counter((x.get("subject"), str(x.get("relatedStocks"))[:20]) for x in t3 if not str(x.get("stockCodes") or "").strip()).most_common(12))
    # tek hisse kaynagi (sektor sayfasi, telefon bildirimi)
    t7 = hepsi.get(("", 7))
    if t7:
        say = collections.Counter(c.strip() for x in t7 for c in str(x.get("stockCodes") or "").split(",") if c.strip())
        bos, eks = 0, []
        denek = [c for c, _ in say.most_common(25)] + [c for c, _ in list(say.items())[-25:]]
        sinir = datetime.combine(bugun - timedelta(days=7), datetime.min.time())
        t = time.time()
        for c in dict.fromkeys(denek):
            h = k._hisse(c); b = [x for x in (k._bicimle(z, sinir) for z in h) if x]
            bos += not h
            if len(b) != say[c]: eks.append((c, len(h), len(b), say[c]))
        print("tek hisse: denenen", len(set(denek)), "bos donen", bos, "farkli", len(eks), eks[:20], round(time.time()-t), "sn")
