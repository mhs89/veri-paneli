import sys, re
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from kap_oku import sayfa
d = sayfa("https://www.kap.org.tr/tr/Bildirim/1694197")
for ara in ("Yatırım Faaliyetlerinden Gelirler", "01.07.2026", "Uzun Vadeli Borçlanmalar"):
    j = d.find(ara); b = d.rfind("<tr", 0, j); s = d[b:b + 9000]
    print("@@", ara, j); print("HAM", re.sub(r"\s+", " ", s)[:7000].replace("><", ">\n<"))
from borsapy._providers.kap import get_kap_provider
for k in ("THYAO", "BIMAS", "GARAN", "LINK"):
    x = get_kap_provider().get_disclosures(k, limit=1000); print("LISTE", k, len(x), x["Date"].iloc[-1], x["Date"].iloc[0])
