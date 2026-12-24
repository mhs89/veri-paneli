import sys, time, json, collections
from datetime import datetime, timedelta
sys.path.insert(0, ".")
import httpx
from concurrent.futures import ThreadPoolExecutor
from src import kap_akisi as k
from src.kap_denetimi import LISTE_URL, dene
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json", "Accept": "application/json", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"}
bugun = (datetime.utcnow() + timedelta(hours=3)).date()
def sor(a, b, s):
    def al():
        r = httpx.post(LISTE_URL, timeout=60, headers=H, json={"fromDate": a.isoformat(), "toDate": b.isoformat(), "mkkMemberOidList": [], "disclosureClass": s, "subjectList": []})
        r.raise_for_status(); j = r.json(); assert isinstance(j, list), str(j)[:200]; return j
    return dene(al, kez=3)
no = lambda u: u.rsplit("/", 1)[1]
C = collections.Counter
print("genel sayfa:")
def kd(s): return [c.strip() for c in str(s or "").replace("[", "").replace("]", "").split(",") if c.strip()]
import borsapy as bp
t = time.time(); sirket = bp.companies(); print("sirket listesi", len(sirket), list(sirket.columns), round(time.time()-t, 1)); pay = set(sirket.iloc[:, 0].astype(str))
print("ISCTR,YKB,YKBNK,JCRAV,EKTVK,AKM", [c in pay for c in ("ISCTR", "YKB", "YKBNK", "JCRAV", "EKTVK", "AKM")])
eski = k.son(3); en = {no(x["url"]): x for x in eski}
time.sleep(1); j = sor(bugun - timedelta(days=3), bugun, ""); T = {str(x["disclosureIndex"]): x for x in j}
print("ekran", len(eski), "tekil", len(en), "sorgu", len(T), "sorguda hic yok", [(en[n]["kod"], en[n]["baslik"], en[n]["tarih"]) for n in set(en) - set(T)][:8])
faz = [T[n] for n in en if n in T and not T[n]["stockCodes"]]
print("ekranda olup stockCodes bos", len(faz), C(x["subject"] for x in faz))
dkb = [x for x in j if not (x["stockCodes"] or "").strip()]
print("kodsuz", len(dkb), "iliskili dolu", sum(bool(x["relatedStocks"]) for x in dkb), C(x["subject"] for x in dkb).most_common(25))
print("iliskili ornek", [(x["subject"], x["relatedStocks"]) for x in dkb if "," in str(x["relatedStocks"])][:4], [(x["stockCodes"], x["relatedStocks"], x["subject"]) for x in j if x["stockCodes"] and x["relatedStocks"]][:6])
def sayi(kosul): return len([1 for x in j if kosul(x)])
S = lambda x: bool(set(kd(x["stockCodes"])) & pay); R = lambda x: bool(set(kd(x["relatedStocks"])) & pay)
dk = lambda x: "devre kesici" in k._kucuk(x["subject"])
print("payli kod", sayi(S), "payli ya da iliskili", sayi(lambda x: S(x) or R(x)), "devre kesici haric", sayi(lambda x: (S(x) or R(x)) and not dk(x)), "devre kesici", sayi(dk), "hisse-gun", len({(x["relatedStocks"], x["publishDate"][:10]) for x in j if dk(x)}))
yeni = {n for n, x in T.items() if S(x) or R(x)}
print("yeni kuralda ekrandan dusen", [(en[n]["kod"], T[n]["stockCodes"], T[n]["relatedStocks"], T[n]["subject"]) for n in en if n in T and n not in yeni][:10])
eks = [T[n] for n in yeni - set(en)]; print("eksikti", len(eks), "devre haric", len([x for x in eks if not dk(x)]), "hisse", len({c for x in eks for c in kd(x["stockCodes"]) + kd(x["relatedStocks"]) if c in pay}))
print("eksik konular", C(x["subject"] for x in eks).most_common(15))
print("payi olmayan kod", C(x["stockCodes"] for x in j if (x["stockCodes"] or "").strip() and not S(x)).most_common(20))
print("ozet kaynagi", [(x["kapTitle"], x["subject"], x["summary"]) for x in dkb if x["relatedStocks"]][:4])
j7 = sor(bugun - timedelta(days=7), bugun, ""); print("7 gun tek sorgu", len(j7), min(x["publishDate"][6:10]+x["publishDate"][3:5]+x["publishDate"][:2] for x in j7))
# onceki sessiz bos donus
h = [len(k._hisse(c)) for c in ("THYAO", "ASELS", "GARAN", "ARDYZ")]; print("tek hisse ard arda", h)
try: print("hata", len(bp.Ticker("ARDYZ").news))
except Exception as e: print("hata", type(e).__name__, str(e)[:200])
