import sys, time, collections
sys.path.insert(0, ".")
from datetime import datetime, timedelta
from src import kap_akisi as k, kap_anlasma as ka
print("genel sayfa:")
t = time.time()
try: p = ka._piyasa_degerleri(); print("piyasa degeri", len(p), round(time.time() - t, 1), "sn")
except Exception as e: p = {}; print("piyasa degeri HATA", type(e).__name__, str(e)[:100])
from src.evren import endeks_uyeleri
yuz = set(endeks_uyeleri("XU100")); 
for g in (1, 3, 7):
    t = time.time(); s = k.son(g, paylar=set(p) or None, oncelik=yuz); sn = round(time.time() - t, 1)
    c = collections.Counter(x["kategori"] for x in s)
    print(g, "gun:", len(s), "devre haric", len(s) - c[k.DEVRE], sn, "sn, hisse", len({q for x in s for q in x["kodlar"]}), dict(c), s[0]["tarih"], s[0]["saat"], s[-1]["tarih"], s[-1]["saat"], "tekil", len({x["url"] for x in s}))
print([(x["kod"], x["baslik"], x["saat"]) for x in s if x["kategori"] != k.DEVRE][:8])
print("tedbir", [(x["kod"], x["baslik"], x["ozet"][:60]) for x in s if x["kategori"] == "Tedbir / VBTS"][:4])
b = datetime.now().date(); h = ka._liste(3); print("anlasma listesi", len(h))
oda = sum(len(k._sor(b - timedelta(days=i), b - timedelta(days=i), "ODA")) for i in range(8)); tek = k._sor(b - timedelta(days=7), b)
print("7 gun: tek tek ODA", oda, "toplu ODA+", len([x for x in k._sor(b - timedelta(days=7), b, 'ODA')]), "toplu hepsi", len(tek))
