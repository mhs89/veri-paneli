import sys, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
from src import tms29, oranlar as o, nominal, kap_bilanco as kb, kap_sinyalleri as ks
nominal.listede_mi = lambda k: False
from src import sirket_raporu as sr
tms29.yukle()
def dene(fn, k=5):
    for i in range(k):
        try: return fn()
        except Exception as e: son = e; time.sleep(4 * (i + 1))
    raise son
f = lambda v: "-" if v is None or pd.isna(v) else f"{v/1e6:.1f}"
for k in "ATATR EKDMR REEDR PKENT BRSAN BRYAT EGEEN SDTTR RUBNS SAMAT LXGYO DOFRB BTCIM BVSAN MRSHL GOLTS TEHOL USHOL".split():
    try:
        d = dene(lambda: sr.uzun_ceyrekler(k, "XI_29", 8)); ky = o.kalemleri_ayikla(d, "sanayi"); ad = [o._norm(i) for i in d.index]
        for s in ("hisse senedi ihraç primleri", "kardan ayrılan kısıtlanmış yedekler"):
            i = [j for j, a in enumerate(ad) if a.startswith(o._norm(s))][:1]
            if i: print("KUSKU", k, s[:12], " ".join(f"{c[2:]}={f(v)}" for c, v in pd.to_numeric(d.iloc[i[0]], errors='coerce').items()))
        b = dene(lambda: ks.bildirimler(k, limit=1000)); x = dene(lambda: kb.topla(b)); s, y = (x or {}).get("son"), (x or {}).get("yil")
        print("KUSKU", k, "rapor", [(str(z["tarih"])[:10]) for z in kb.finansal_raporlar(b)][:5], "parasal", f((s or {}).get("kum", {}).get("parasal")), "yil parasal", f((y or {}).get("kum", {}).get("parasal")),
              "| bil0 ozk", f((s or {}).get("bil0", {}).get("ozkaynak")), "yil ozk", f((y or {}).get("bil", {}).get("ozkaynak")), "isy", f((ky.get("ozkaynak_ana") or {}).get("2025Q4")),
              "| yil net", f((y or {}).get("kum", {}).get("net")), "isy", f((ky.get("ana_net") or {}).get("2025Q4")), "| 25Q3 net", f(((s or {}).get("kum0") or {}).get("net")), "isy", f((ky.get("ana_net") or {}).get("2025Q3")), flush=True)
    except Exception: print("KUSKU", k, "HATA", traceback.format_exc()[-200:].replace("\n", " "), flush=True)
