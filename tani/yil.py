import sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
from src import kap_denetimi as kd, kap_bilanco as kb, kap_anlasma as ka
for k, no in (("TRALT", 1562969), ("MAVI", 1573605), ("BAHKM", 1568898), ("MANAS", 1564182), ("BESTE", 1559412), ("ECZYT", 1564747), ("UFUK", 1556614), ("BURCE", 1570586), ("EUREN", 1564041), ("JANTS", 1563193), ("ULUSE", 1571960), ("ULUSE", 1571418), ("VERTU", 1564647)):
    def al():
        y = httpx.get(kb.URL.format(no=no), headers=ka.BASLIK, timeout=30, follow_redirects=True); y.raise_for_status(); return y.text
    s = kd.dene(al, 6, 5); r = kb.ayristir(s); o = kb.ozetle(r)
    print("YIL", k, no, len(s), {a: r[a] for a in ("nitelik", "carpan", "para", "bicim")}, "roller", {rol: (len(t["satirlar"]), [str(x[1]) for x in t["sutunlar"]][:4]) for rol, t in list(r["tablolar"].items())[:6]}, "ozet", o and (o["baslangic"], o["bitis"], o["nitelik"], o["bil0_tarih"], o["kum"] and o["kum"]["net"]))
    if not o: print("   baslik", re.sub(r"\s+", " ", kb._sade(s[s.find("Sunum Para"):][:600]))[:300])
