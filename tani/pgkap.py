import os, sys, re, time
sys.path.insert(0, os.getcwd())
import httpx
from src import kap_anlasma as ka, kap_bilanco as kb, kap_denetimi as kd
h = kd.dene(lambda: httpx.get(ka.KAP_URL.format(no="1695827"), headers=ka.BASLIK, timeout=60, follow_redirects=True).text, 5, 5)
print(len(h), [f for f in dir(kb) if not f.startswith("__")])
r = kd.dene(lambda: kb.indir("1695827"), 3, 5)
print({k: (v if not isinstance(v, dict) else {a: b for a, b in v.items()}) for k, v in r.items()} if isinstance(r, dict) else r)
t = ka._temizle(h)
for ad in ("Nakit ve Nakit Benzerleri", "Finansal Yatırımlar", "Kısa Vadeli Borçlanmalar", "Uzun Vadeli Borçlanmaların Kısa Vadeli Kısımları", "Uzun Vadeli Borçlanmalar", "Kiralama İşlemlerinden Borçlar", "Sunum Para Birimi"):
    for m in list(re.finditer(ad, t))[:4]: print(ad, "|", t[m.start():m.start()+170])
