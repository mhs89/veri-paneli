import os, re, sys, time
sys.path.insert(0, os.getcwd())
import httpx
from src import kap_anlasma as ka, kap_denetimi as kd
c = httpx.Client(headers=ka.BASLIK, timeout=30, follow_redirects=True)
for no in ("1715440", "1713891", "1715486", "1715459"):
    h = kd.dene(lambda: c.get(ka.KAP_URL.format(no=no)).text, 4, 5)
    print("\n=====", no, len(h), [ (m.start(), h[m.start()-30:m.start()+50].replace("\n"," ")) for m in list(re.finditer(r"[a-zA-Z-]+_role_\d+|taxonomy-field-name", h))[:4]])
    if no == "1715440":
        i = h.find("Payların Geri Alınmasına İlişkin"); print("HAM", h[i-200:i+200])
        for ad in ("Azami", "Başlangıç", "Nominal"):
            i = h.find(ad); print("HAM", ad, i, h[max(0, i-1500):i+900] if i > 0 else "")
    t = ka._temizle(h); i = max(0, t.find("Geri Alım")-200); print("METIN", len(t), t[i:i+7000])
    time.sleep(2)
